import { inferPlot, plotLayout, type PlotRequest } from './plotInference';

self.addEventListener('message', async (event: MessageEvent<PlotRequest>) => {
  const { id, pixels } = event.data;
  try {
    if (pixels) self.postMessage({ id, result: await inferPlot(pixels) });
    else self.postMessage({ id, layout: await plotLayout() });
  } catch (error) {
    self.postMessage({ id, error: error instanceof Error ? error.message : 'Classifier unavailable.' });
  }
});
