import asyncio
import hashlib
import unittest
from unittest.mock import AsyncMock, patch

import pymupdf as fitz

from backend import pipeline, publisher_sensors_table as sensors
from backend.publisher_catalog import PUBLISHER_TABLES
from backend.publisher_table import publisher_table_intent


CLAIM = (
    f"In DOI {sensors.DOI}, was the reported field RMSE for the soil-specific laboratory calibration "
    "(SSCL) below 0.045 m³/m³ for Ukraine profile 1 at a depth of {} cm?"
)
SOURCE = PUBLISHER_TABLES[sensors.TABLE_KEY]


def _center(page, x, y, value):
    page.insert_text((x - fitz.get_text_length(value, fontsize=8) / 2, y), value, fontname="testfont", fontsize=8)


def _pdf(*, method="SSCL", scope_cell="0.10; 0.90", missing_cell=False):
    # Deliberately use synthetic RMSEs that differ from the published values.
    with fitz.open() as document:
        for _ in range(16):
            document.new_page(width=595.276, height=841.89)
        document[0].insert_text((50, 100), f"https://doi.org/{sensors.DOI}")
        methods = document[4]
        methods.insert_text((166, 696), "Ukraine (UKR, Table 2). Sensors were installed at two depths,")
        methods.insert_text((166, 710), "0.1 and 0.9 m, respectively, in two profiles with one sensor at each depth.")
        methods.insert_text((385, 169), "Sensor Depths", fontsize=8)
        methods.insert_text((411, 181), "(m)", fontsize=8)
        methods.insert_text((69, 287), "UKR", fontsize=8)
        methods.insert_text((398, 287), scope_cell, fontsize=8)
        table = document[11]
        table.insert_font(fontname="testfont", fontbuffer=fitz.Font("helv").buffer)
        table.insert_text((166, 84), "Table 5. Root mean square error (RMSE, m3/m3) from field tests.")
        table.insert_text((50, 279), "Note: SSCL = soil-specific calibration based on laboratory data;")
        xs = (73, 132, 177, 222, 271, 324, 376, 428, 480, 533)
        headers = ("Field Test", method, "UCL", "SSCF", "1PC Min", "1PC", "1PC Max", "n (1PC)", "VWCmin", "VWCmax")
        for x, header in zip(xs, headers, strict=True):
            _center(table, x, 144 if x == 324 else 150, header)
        _center(table, 324, 156, "Mean")
        rows = ("GN2.1", "GN2.2", "UKR 1–10", "UKR 2–10", "UKR 1–90", "UKR 2–90", "GN1", "TH")
        values = ("0.011", "0.012", "0.043", "0.064", "0.082", "0.024", "0.017", "0.018")
        ys = (173, 185, 197, 208, 220, 232, 244, 256)
        for y, row, value in zip(ys, rows, values, strict=True):
            cells = (row, value, "0.095", "0.015", "0.011", "0.015", "0.021", "5", "8.0", "25.0")
            for x, cell in zip(xs, cells, strict=True):
                if not (missing_cell and row == "UKR 1–10" and x == 132):
                    _center(table, x, y, cell)
        return document.tobytes()


class SensorsPublisherTableTests(unittest.TestCase):
    def setUp(self):
        self.model = self.enterContext(patch.object(
            pipeline, "json_response", AsyncMock(side_effect=AssertionError("scoped review reached the general model")),
        ))

    def _pin(self, data, *, resolved_url=None):
        mirror, _ = sensors.VERIFIED_PDF_MIRRORS[sensors.DOI]
        self.enterContext(patch.dict(sensors.VERIFIED_PDF_MIRRORS, {
            sensors.DOI: (mirror, hashlib.sha256(data).hexdigest()),
        }))
        return self.enterContext(patch.object(
            sensors, "_download", AsyncMock(return_value=(data, resolved_url or mirror["pdf_url"])),
        ))

    def test_workbench_uses_the_bound_sscl_cells(self):
        fetch = self._pin(_pdf())
        for depth, stance, value in ((10, "SUPPORTS", "0.043"), (90, "REFUTES", "0.082")):
            with self.subTest(depth=depth):
                result = asyncio.run(pipeline.analyze(CLAIM.format(depth), "Earth and environmental science"))
                row, = result.synthesis_matrix
                self.assertEqual(row.status, "SINGLE_STUDY")
                self.assertEqual((result.source_reports[0].state, result.source_reports[0].source), ("ok", "Sensors"))
                evidence, = row.evidence
                self.assertEqual((evidence.url, evidence.locator, evidence.stance), (SOURCE["url"], "Table 5", stance))
                measurement = evidence.table_measurement
                self.assertEqual((measurement.value, measurement.unit, measurement.row_value, measurement.column_header),
                                 (value, "m³/m³", f"UKR 1–{depth}", "SSCL"))
        self.model.assert_not_awaited()
        self.assertEqual(fetch.await_count, 2)

    def test_workbench_keeps_unreported_depth_open(self):
        fetch = self._pin(_pdf())
        result = asyncio.run(pipeline.analyze(CLAIM.format(50), "Earth and environmental science"))
        row, = result.synthesis_matrix
        self.assertEqual((row.status, row.evidence, result.papers[0].findings), ("UNTESTED", [], []))
        self.assertEqual(result.source_reports[0].state, "ok")
        self.assertIn("page 5 reports sensors at 10 cm and 90 cm", row.consensus_summary)
        self.model.assert_not_awaited()
        fetch.assert_awaited_once()

    def test_damaged_column_mapping_or_depth_proof_is_unavailable_even_with_known_bytes(self):
        for options in ({"method": "UCL"}, {"scope_cell": "0.10; 0.50"}, {"missing_cell": True}):
            with self.subTest(options=options):
                self._pin(_pdf(**options))
                result = asyncio.run(pipeline.analyze(CLAIM.format(50), "Earth and environmental science"))
                self.assertEqual(result.source_reports[0].state, "unavailable")
                self.assertEqual(result.synthesis_matrix[0].status, "UNTESTED")
                self.assertNotIn("no SSCL RMSE", result.synthesis_matrix[0].consensus_summary)

    def test_unregistered_pdf_and_unrelated_claims_cannot_use_the_bound_table(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            sensors.read_pinned_pdf(_pdf())
        self._pin(_pdf(), resolved_url="https://example.org/other.pdf")
        result = asyncio.run(pipeline.analyze(CLAIM.format(10), "Earth and environmental science"))
        self.assertEqual(result.source_reports[0].state, "unavailable")
        claim = CLAIM.format(10)
        for different in (
            claim.replace("(SSCL)", "(SSCF)"), claim.replace("RMSE", "MAE"), claim.replace("m³/m³", "%"),
            claim.replace("Ukraine", "Thailand"), claim.replace("profile 1", "profile 3"),
            claim.replace(sensors.DOI, "10.3390/s24113291"),
        ):
            with self.subTest(claim=different):
                self.assertIsNone(publisher_table_intent(different))
