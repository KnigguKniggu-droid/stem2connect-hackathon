"""Build the editable STEM2Connect Mobile MIT App Inventor project with Python 3."""

import itertools
import json
from pathlib import Path
import string
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


PROJECT = "Stem2ConnectMobile"
PACKAGE = "appinventor.ai_stem2connect.Stem2ConnectMobile"
APP_LABEL = "STEM2Connect Mobile"
MIT_VERSION = "233"
BLOCK_VERSION = "37"
STORAGE_TAG = "stem2connect-workbench-address-v1"
DIGITS = string.digits
DNS_CHARS = string.ascii_letters + DIGITS
URL_CHARS = DNS_CHARS + "-._~:/%"
PROMPT = "Enter your workbench URL and tap Open."
INVALID = "Use https:// or a private LAN IPv4 address with http://."
BROWSER_PROMPT = "Tap Open to save a valid workbench address first."
BROWSER_ADDRESS = "Copy the saved address above and paste it into your browser."
LOAD_ERROR = "Could not open the workbench. Check the URL and network."
FILE_ROOT = Path(__file__).resolve().parent


class Blockly:
    """Write the XML shapes used by the MIT App Inventor Blocks editor."""

    def __init__(self):
        self.ids = itertools.count(1)
        self.root = ET.Element("xml", xmlns="https://developers.google.com/blockly/xml")

    def block(self, kind, *, fields=(), values=(), statements=(), mutation=None, args=()):
        block = ET.Element("block", type=kind, id=f"stem2connect{next(self.ids)}")
        if mutation is not None or args:
            node = ET.SubElement(block, "mutation", {"xmlns": "http://www.w3.org/1999/xhtml", **(mutation or {})})
            for tag, name in args:
                ET.SubElement(node, tag, name=name)
        for name, value in fields:
            ET.SubElement(block, "field", name=name).text = str(value)
        for name, value in values:
            ET.SubElement(block, "value", name=name).append(value)
        for name, stack in statements:
            if stack:
                for left, right in zip(stack, stack[1:]):
                    ET.SubElement(left, "next").append(right)
                ET.SubElement(block, "statement", name=name).append(stack[0])
        return block

    def place(self, block, x, y):
        block.set("x", str(x))
        block.set("y", str(y))
        self.root.append(block)

    def text(self, value):
        return self.block("text", fields=[("TEXT", value)])

    def number(self, value):
        return self.block("math_number", fields=[("NUM", value)])

    def boolean(self, value):
        return self.block("logic_boolean", fields=[("BOOL", "TRUE" if value else "FALSE")])

    def get(self, name):
        return self.block("lexical_variable_get", fields=[("VAR", name)])

    def set(self, name, value):
        return self.block("lexical_variable_set", fields=[("VAR", name)], values=[("VALUE", value)])

    def define(self, name, value):
        return self.block("global_declaration", fields=[("NAME", name)], values=[("VALUE", value)])

    def cond(self, test, yes, no=()):
        return self.block(
            "controls_if", values=[("IF0", test)], statements=[("DO0", yes), ("ELSE", no)],
            mutation={"else": "1"} if no else None,
        )

    def choose(self, test, yes, no):
        return self.block("controls_choose", values=[("TEST", test), ("THENRETURN", yes), ("ELSERETURN", no)])

    def negate(self, value):
        return self.block("logic_negate", values=[("BOOL", value)])

    def combine(self, operator, *values):
        kind = "logic_operation" if operator == "AND" else "logic_or"
        result = values[0]
        for value in values[1:]:
            result = self.block(kind, fields=[("OP", operator)], values=[("A", result), ("B", value)],
                                mutation={"items": "2"})
        return result

    def compare(self, operator, left, right):
        return self.block("math_compare", fields=[("OP", operator)], values=[("A", left), ("B", right)])

    def length(self, value):
        return self.block("text_length", values=[("VALUE", value)])

    def starts(self, text, prefix):
        index = self.block("text_starts_at", values=[("TEXT", text), ("PIECE", self.text(prefix))])
        return self.compare("EQ", index, self.number(1))

    def contains(self, text, piece):
        return self.block(
            "text_contains", fields=[("OP", "CONTAINS")], values=[("TEXT", text), ("PIECE", piece)],
            mutation={"mode": "CONTAINS"},
        )

    def split(self, text, separator):
        return self.block("text_split", fields=[("OP", "SPLIT")],
                          values=[("TEXT", text), ("AT", self.text(separator))], mutation={"mode": "SPLIT"})

    def segment(self, text, start, length):
        return self.block("text_segment", values=[("TEXT", text), ("START", start), ("LENGTH", length)])

    def item(self, collection, index):
        return self.block("lists_select_item", values=[("LIST", collection), ("NUM", self.number(index))])

    def list_size(self, collection):
        return self.block("lists_length", values=[("LIST", collection)])

    def each(self, name, collection, body):
        return self.block("controls_forEach", fields=[("VAR", name)], values=[("LIST", collection)],
                          statements=[("DO", body)])

    def positions(self, name, length, body):
        return self.block(
            "controls_forRange", fields=[("VAR", name)],
            values=[("START", self.number(1)), ("END", length), ("STEP", self.number(1))],
            statements=[("DO", body)],
        )

    def scoped(self, name, value, body, *, returns=False):
        return self.block(
            "local_declaration_expression" if returns else "local_declaration_statement",
            fields=[("VAR0", name)], values=[("DECL0", value), ("RETURN", body)] if returns else [("DECL0", value)],
            statements=[] if returns else [("STACK", body)], args=[("localname", name)],
        )

    def after(self, body, value):
        return self.block("controls_do_then_return", values=[("VALUE", value)], statements=[("STM", body)])

    def procedure(self, name, params, body, *, returns=False):
        return self.block(
            "procedures_defreturn" if returns else "procedures_defnoreturn",
            fields=[("NAME", name), *((f"VAR{index}", param) for index, param in enumerate(params))],
            values=[("RETURN", body)] if returns else [],
            statements=[] if returns else [("STACK", body)], args=[("arg", param) for param in params],
        )

    def call(self, name, *values, returns=True):
        return self.block(
            "procedures_callreturn" if returns else "procedures_callnoreturn",
            fields=[("PROCNAME", name)], mutation={"name": name},
            args=[("arg", param) for param, _ in values],
            values=[(f"ARG{index}", value) for index, (_, value) in enumerate(values)],
        )

    def event(self, kind, instance, event, body):
        return self.block(
            "component_event", fields=[("COMPONENT_SELECTOR", instance)], statements=[("DO", body)],
            mutation={"component_type": kind, "is_generic": "false", "instance_name": instance,
                      "event_name": event},
        )

    def event_argument(self, name):
        return self.block("lexical_variable_get", fields=[("VAR", name)], args=[("eventparam", name)])

    def method(self, kind, instance, method, *values):
        return self.block(
            "component_method", fields=[("COMPONENT_SELECTOR", instance)],
            values=[(f"ARG{index}", value) for index, value in enumerate(values)],
            mutation={"component_type": kind, "method_name": method, "is_generic": "false",
                      "instance_name": instance},
        )

    def property(self, kind, instance, name, value=None):
        return self.block(
            "component_set_get", fields=[("COMPONENT_SELECTOR", instance), ("PROP", name)],
            values=[] if value is None else [("VALUE", value)],
            mutation={"component_type": kind, "property_name": name, "is_generic": "false",
                      "instance_name": instance, "set_or_get": "get" if value is None else "set"},
        )

    def xml(self):
        ET.SubElement(self.root, "yacodeblocks",
                      {"xmlns": "http://www.w3.org/1999/xhtml", "ya-version": MIT_VERSION,
                       "language-version": BLOCK_VERSION})
        ET.indent(self.root, space="  ")
        return ET.tostring(self.root, encoding="utf-8", short_empty_elements=False) + b"\n"


def url_blocks(b):
    g, t, n = b.get, b.text, b.number
    both = lambda *conditions: b.combine("AND", *conditions)
    either = lambda *conditions: b.combine("OR", *conditions)

    allowed = b.scoped(
        "valid", b.boolean(True),
        b.after([b.positions("position", b.length(g("value")), [
            b.cond(b.negate(b.contains(g("alphabet"), b.segment(g("value"), g("position"), n(1)))),
                   [b.set("valid", b.boolean(False))]),
        ])], g("valid")), returns=True,
    )
    b.place(b.procedure("OnlyCharacters", ["value", "alphabet"], allowed, returns=True), 1120, 36)

    def chars(value, alphabet):
        return b.call("OnlyCharacters", ("value", value), ("alphabet", t(alphabet)))

    label = b.choose(
        both(b.compare("GT", b.length(g("label")), n(0)), b.compare("LTE", b.length(g("label")), n(63))),
        both(chars(g("label"), DNS_CHARS + "-"),
             chars(b.segment(g("label"), n(1), n(1)), DNS_CHARS),
             chars(b.segment(g("label"), b.length(g("label")), n(1)), DNS_CHARS)),
        b.boolean(False),
    )
    b.place(b.procedure("ValidDnsLabel", ["label"], label, returns=True), 1120, 510)

    hostname = b.scoped(
        "valid", both(b.contains(g("host"), t(".")), b.compare("LTE", b.length(g("host")), n(253)),
                      b.negate(b.starts(g("host"), ".")), b.negate(b.contains(g("host"), t("..")))),
        b.after([
            b.each("label", b.split(g("host"), "."), [
                b.cond(b.negate(b.call("ValidDnsLabel", ("label", g("label")))), [b.set("valid", b.boolean(False))]),
            ]),
            b.cond(b.compare("GT", b.length(g("host")), n(0)), [
                b.cond(b.contains(t("."), b.segment(g("host"), b.length(g("host")), n(1))),
                       [b.set("valid", b.boolean(False))]),
            ]),
        ], g("valid")), returns=True,
    )
    b.place(b.procedure("ValidDnsHost", ["host"], hostname, returns=True), 1120, 980)

    octet = b.choose(
        both(b.compare("GT", b.length(g("octet")), n(0)), b.compare("LTE", b.length(g("octet")), n(3)),
             chars(g("octet"), DIGITS),
             b.negate(both(b.compare("GT", b.length(g("octet")), n(1)), b.starts(g("octet"), "0")))),
        b.compare("LTE", g("octet"), n(255)), b.boolean(False),
    )
    b.place(b.procedure("ValidOctet", ["octet"], octet, returns=True), 1790, 36)

    def ip_octet(position):
        return b.item(g("octets"), position)

    private = b.scoped(
        "octets", b.split(g("host"), "."),
        b.choose(
            both(b.compare("EQ", b.list_size(g("octets")), n(4)),
                 b.negate(b.starts(g("host"), ".")), b.negate(b.contains(g("host"), t(".."))),
                 b.negate(b.contains(t("."), b.segment(g("host"), b.length(g("host")), n(1))))),
            b.choose(
                both(*(b.call("ValidOctet", ("octet", ip_octet(position))) for position in range(1, 5))),
                either(
                    b.compare("EQ", ip_octet(1), n(10)),
                    both(b.compare("EQ", ip_octet(1), n(172)), b.compare("GTE", ip_octet(2), n(16)),
                         b.compare("LTE", ip_octet(2), n(31))),
                    both(b.compare("EQ", ip_octet(1), n(192)), b.compare("EQ", ip_octet(2), n(168))),
                ),
                b.boolean(False),
            ),
            b.boolean(False),
        ), returns=True,
    )
    b.place(b.procedure("PrivateIpv4", ["host"], private, returns=True), 1790, 500)

    port = b.choose(
        both(b.compare("GT", b.length(g("port")), n(0)), b.compare("LTE", b.length(g("port")), n(5)),
             chars(g("port"), DIGITS)),
        both(b.compare("GTE", g("port"), n(1)), b.compare("LTE", g("port"), n(65535))),
        b.boolean(False),
    )
    b.place(b.procedure("ValidPort", ["port"], port, returns=True), 1790, 1240)

    authority = b.scoped(
        "parts", b.split(g("authority"), ":"),
        b.choose(
            both(b.compare("GT", b.list_size(g("parts")), n(0)),
                 b.compare("LTE", b.list_size(g("parts")), n(2))),
            b.scoped(
                "host", b.item(g("parts"), 1),
                both(
                    b.choose(g("secure"), b.call("ValidDnsHost", ("host", g("host"))),
                             b.call("PrivateIpv4", ("host", g("host")))),
                    b.choose(b.compare("EQ", b.list_size(g("parts")), n(2)),
                             b.call("ValidPort", ("port", b.item(g("parts"), 2))),
                             b.negate(b.contains(g("authority"), t(":")))),
                ), returns=True,
            ),
            b.boolean(False),
        ), returns=True,
    )
    b.place(b.procedure("ValidAuthority", ["authority", "secure"], authority, returns=True), 2400, 36)

    def scheme_length():
        return b.choose(g("secure"), n(8), n(7))

    address = b.scoped(
        "secure", b.starts(g("address"), "https://"),
        b.choose(
            both(either(g("secure"), b.starts(g("address"), "http://")),
                 b.compare("GT", b.length(g("address")), scheme_length()),
                 b.compare("LTE", b.length(g("address")), n(512)), chars(g("address"), URL_CHARS)),
            b.scoped(
                "remainder",
                b.segment(
                    g("address"),
                    b.block("math_add", mutation={"items": "2"}, values=[("NUM0", scheme_length()), ("NUM1", n(1))]),
                    b.block("math_subtract", values=[("A", b.length(g("address"))), ("B", scheme_length())]),
                ),
                b.choose(
                    b.starts(g("remainder"), "/"),
                    b.boolean(False),
                    b.call("ValidAuthority", ("authority", b.item(b.split(g("remainder"), "/"), 1)),
                           ("secure", g("secure"))),
                ),
                returns=True,
            ),
            b.boolean(False),
        ), returns=True,
    )
    b.place(b.procedure("ValidWorkbenchUrl", ["address"], address, returns=True), 2400, 630)


def workbench_blocks():
    b = Blockly()
    g, t = b.get, b.text

    def status(message):
        return b.property("Label", "Status", "Text", t(message))

    def set_address(value):
        return b.property("TextBox", "Address", "Text", value)

    def visible(value):
        return b.property("WebViewer", "Workbench", "Visible", b.boolean(value))

    def load(value):
        return b.call("OpenWorkbench", ("address", value), returns=False)

    def is_android():
        return b.block(
            "logic_compare", fields=[("OP", "EQ")],
            values=[("A", b.property("Form", "Screen1", "Platform")), ("B", t("Android"))],
        )

    b.place(b.define("homeAddress", t("")), 40, 36)
    b.place(b.define("loadFailed", b.boolean(False)), 340, 36)
    b.place(b.procedure("OpenWorkbench", ["address"], [
        b.cond(b.call("ValidWorkbenchUrl", ("address", g("address"))), [
            b.set("global homeAddress", g("address")),
            set_address(g("address")),
            b.method("TinyDB", "Preferences", "StoreValue", t(STORAGE_TAG), g("address")),
            b.set("global loadFailed", b.boolean(False)),
            visible(True),
            status("Opening workbench…"),
            b.method("TextBox", "Address", "HideKeyboard"),
            b.method("WebViewer", "Workbench", "GoToUrl", g("address")),
        ], [status(INVALID)]),
    ]), 540, 36)

    b.place(b.event("Form", "Screen1", "Initialize", [
        b.cond(b.negate(is_android()), [
            b.property("Button", "OpenInBrowser", "Text", t("Browser address")),
        ]),
        b.set("global homeAddress", b.method("TinyDB", "Preferences", "GetValue", t(STORAGE_TAG), t(""))),
        set_address(g("global homeAddress")),
        b.cond(b.compare("GT", b.length(g("global homeAddress")), b.number(0)), [
            load(g("global homeAddress")),
        ]),
    ]), 40, 160)
    b.place(b.event("Button", "OpenAddress", "Click", [
        load(b.block("text_trim", values=[("TEXT", b.property("TextBox", "Address", "Text"))])),
    ]), 40, 480)
    b.place(b.event("Button", "Home", "Click", [
        b.cond(b.compare("GT", b.length(g("global homeAddress")), b.number(0)),
               [load(g("global homeAddress"))], [status(PROMPT)]),
    ]), 40, 630)
    b.place(b.event("Button", "OpenInBrowser", "Click", [
        b.cond(b.call("ValidWorkbenchUrl", ("address", g("global homeAddress"))), [
            b.cond(is_android(), [
                b.property("ActivityStarter", "BrowserLauncher", "DataUri", g("global homeAddress")),
                b.method("ActivityStarter", "BrowserLauncher", "StartActivity"),
            ], [
                set_address(g("global homeAddress")),
                status(BROWSER_ADDRESS),
            ]),
        ], [status(BROWSER_PROMPT)]),
    ]), 540, 920)
    b.place(b.event("WebViewer", "Workbench", "PageLoaded", [
        b.cond(b.negate(g("global loadFailed")), [
            # iOS can report PageLoaded for its own load-failure HTML.
            b.cond(b.combine("OR", is_android(), b.call("ValidWorkbenchUrl", ("address", b.event_argument("url")))), [
                status("Page loaded."),
            ], [
                b.set("global loadFailed", b.boolean(True)),
                status(LOAD_ERROR),
            ]),
        ]),
    ]), 40, 920)
    b.place(b.event("WebViewer", "Workbench", "ErrorOccurred", [
        b.set("global loadFailed", b.boolean(True)),
        status(LOAD_ERROR),
    ]), 40, 1120)
    b.place(b.event("WebViewer", "Workbench", "BeforePageLoad", [
        b.cond(b.compare("GT", b.length(g("global homeAddress")), b.number(0)), [
            b.cond(b.negate(b.call("ValidWorkbenchUrl", ("address", b.event_argument("url")))), [
                b.set("global loadFailed", b.boolean(True)),
                b.method("WebViewer", "Workbench", "StopLoading"),
                visible(False),
                status("Navigation paused. Use the workbench address shown above."),
            ]),
        ]),
    ]), 540, 520)
    url_blocks(b)
    return b.xml()


def form_design():
    def component(name, kind, version, uid, **properties):
        if "children" in properties:
            properties["$Components"] = properties.pop("children")
        return {"$Name": name, "$Type": kind, "$Version": str(version), "Uuid": str(uid), **properties}

    teal = "&HFF0F766E"
    white = "&HFFFFFFFF"
    ink = "&HFF17212B"
    subtle = "&HFF435466"
    background = "&HFFF4F7FA"
    url = component("Address", "TextBox", 14, 101, Width="-2", Hint="https://your-workbench.example",
                    FontSize="15", MultiLine="False", TextColor=ink, BackgroundColor=white)
    open_button = component("OpenAddress", "Button", 7, 102, Width="-1050", Text="Open", TextColor=white,
                            BackgroundColor=teal, FontBold="True")
    home = component("Home", "Button", 7, 103, Width="-1050", Text="Home", TextColor=ink,
                     BackgroundColor="&HFFE3EBF0")
    actions = component("Actions", "HorizontalArrangement", 4, 104, Width="-2",
                        children=[open_button, home])
    browser = component("OpenInBrowser", "Button", 7, 109, Width="-2", Text="Open in browser",
                        TextColor=ink, BackgroundColor="&HFFE3EBF0")
    status = component("Status", "Label", 5, 105, Width="-2", Text=PROMPT, FontSize="13", TextColor=subtle)
    toolbar = component("Toolbar", "VerticalArrangement", 4, 106, Width="-2", BackgroundColor=background,
                        children=[url, actions, browser, status])
    viewer = component("Workbench", "WebViewer", 10, 107, Width="-2", Height="-2", Visible="False",
                       FollowLinks="False", IgnoreSslErrors="False")
    db = component("Preferences", "TinyDB", 3, 108, Namespace="stem2connect.mobile")
    launcher = component("BrowserLauncher", "ActivityStarter", 6, 110, Action="android.intent.action.VIEW")
    form = component("Screen1", "Form", 31, 0, AppName=APP_LABEL, Title=APP_LABEL,
                     Sizing="Responsive", Scrollable="False", AlignHorizontal="1", PrimaryColor=ink,
                     PrimaryColorDark="&HFF101820", AccentColor=teal, BackgroundColor=background,
                     ActionBar="True", children=[toolbar, viewer, db, launcher])
    design = {"authURL": [], "YaVersion": MIT_VERSION,
              "Source": "Form", "Properties": form}
    return ("#|\n$JSON\n" + json.dumps(design, ensure_ascii=False, separators=(",", ":")) + "\n|#\n").encode()


def write_project():
    properties = (
        f"main={PACKAGE}.Screen1\n"
        f"name={PROJECT}\n"
        "assets=../assets\nsource=../src\nbuild=../build\nversioncode=1\nversionname=1.0\n"
        f"useslocation=False\naname={APP_LABEL}\nsizing=Responsive\nshowlistsasjson=True\n"
        "actionbar=True\ntheme=AppTheme.Light.DarkActionBar\n"
        "color.primary=&HFF17212B\ncolor.primary.dark=&HFF101820\ncolor.accent=&HFF0F766E\n"
    ).encode()
    screen = "src/" + PACKAGE.replace(".", "/") + "/Screen1"
    files = {
        "youngandroidproject/project.properties": properties,
        screen + ".scm": form_design(),
        screen + ".bky": workbench_blocks(),
    }
    path = FILE_ROOT / f"{PROJECT}.aia"
    with ZipFile(path, "w") as archive:
        for name, contents in files.items():
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            archive.writestr(entry, contents, compress_type=ZIP_DEFLATED)
    return path


if __name__ == "__main__":
    print(write_project())
