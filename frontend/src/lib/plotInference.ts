import type { LayersModel, Tensor4D } from '@tensorflow/tfjs';
import { PLOT_FLAG_THRESHOLD, type PlotAudit } from '@/lib/contracts';

type Metadata = {
  labels: string[];
  imageSize?: number;
  veritaslab?: { preprocessing?: string; origin?: string; framework?: string; fit?: 'crop' | 'pad' };
  preprocessing?: string;
};

const CLEAN_CLASS = 'Clean Monotonic Convergence';
const PLOT_CLASSES = [
  'Diverging / Unstable Curve',
  'High-Variance / Noisy Error Bars',
  'Saturating / Diminishing Returns',
  CLEAN_CLASS,
];

type Layout = { width: number; height: number; pad: boolean };
type PlotPixels = { data: Uint8Array<ArrayBuffer>; width: number; height: number };
export type PlotRequest = { id: number; pixels?: PlotPixels };
export type PlotReply = { id: number } & ({ layout: Layout } | { result: PlotAudit } | { error: string });

let loaded: Promise<{ tf: typeof import('@tensorflow/tfjs'); model: LayersModel; metadata: Metadata }> | undefined;
function loadModel() {
  if (!loaded) {
    loaded = (async () => {
      const response = await fetch('/tm-model/metadata.json');
      if (!response.ok) throw new Error('Plot model assets are unavailable.');
      let metadata: Metadata;
      try { metadata = await response.json(); }
      catch { throw new Error('Plot model metadata could not be read.'); }
      if (!Array.isArray(metadata?.labels) || metadata.labels.length !== PLOT_CLASSES.length ||
          PLOT_CLASSES.some((label) => !metadata.labels.includes(label))) {
        throw new Error('Plot model metadata must list the four supported classes.');
      }
      const tf = await import('@tensorflow/tfjs');
      if (typeof document === 'undefined') await tf.setBackend('cpu');
      await tf.ready();
      let model: LayersModel;
      try { model = await tf.loadLayersModel('/tm-model/model.json'); }
      catch { throw new Error('Plot model did not load.'); }
      const input = model.inputs[0]?.shape;
      const output = model.outputs[0]?.shape;
      if (model.inputs.length !== 1 || input?.length !== 4 || input[3] !== 3 ||
          model.outputs.length !== 1 || output?.length !== 2 || output[1] !== metadata.labels.length) {
        model.dispose();
        throw new Error('Plot model inputs or probability labels did not match the classifier.');
      }
      return { tf, model, metadata };
    })().catch((error) => { loaded = undefined; throw error; });
  }
  return loaded;
}

async function getImage(url: string): Promise<HTMLImageElement> {
  const image = new Image();
  image.crossOrigin = 'anonymous';
  image.src = url;
  try { await image.decode(); }
  catch { throw new Error('Figure could not be read by the browser.'); }
  return image;
}

export async function plotLayout(): Promise<Layout> {
  const { model, metadata } = await loadModel();
  const [, height, width] = model.inputs[0].shape;
  return { width: width || metadata.imageSize || 224, height: height || metadata.imageSize || 224, pad: metadata.veritaslab?.fit === 'pad' };
}

export async function preparePixels(url: string, { width, height, pad }: Layout): Promise<PlotPixels> {
  const image = await getImage(url);
  const { naturalWidth, naturalHeight } = image;
  const side = Math.min(naturalWidth, naturalHeight);
  const canvas = document.createElement('canvas');
  canvas.width = pad ? width : side;
  canvas.height = pad ? height : side;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Figure could not be prepared for the classifier.');
  // The team model uses a white square. Older Teachable Machine exports use a center crop.
  if (pad) {
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, width, height);
    const scale = Math.min(width / naturalWidth, height / naturalHeight);
    const w = naturalWidth * scale;
    const h = naturalHeight * scale;
    context.drawImage(image, (width - w) / 2, (height - h) / 2, w, h);
  } else {
    const left = Math.floor((naturalWidth - side) / 2);
    const top = Math.floor((naturalHeight - side) / 2);
    context.drawImage(image, left, top, side, side, 0, 0, side, side);
  }
  const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
  const data = new Uint8Array(pixels.data.buffer, pixels.data.byteOffset, pixels.data.byteLength);
  return { data, width: pixels.width, height: pixels.height };
}

export async function inferPlot(input: PlotPixels): Promise<PlotAudit> {
  const { tf, model, metadata } = await loadModel();
  const { width, height } = await plotLayout();
  const processing = metadata.veritaslab?.preprocessing || metadata.preprocessing || 'teachable-machine';
  const output = tf.tidy(() => {
    const pixels = tf.image.resizeBilinear(tf.browser.fromPixels(input, 3), [height, width]).toFloat();
    const normalized = /zero_to_one|0.?1|divide.?255|rescale.?255/i.test(processing) ? pixels.div(255) : pixels.div(127.5).sub(1);
    const predicted = model.predict(normalized.expandDims(0) as Tensor4D);
    return Array.isArray(predicted) ? predicted[0] : predicted;
  });
  let scores: number[];
  try { scores = Array.from(await output.data()); }
  finally { output.dispose(); }
  if (scores.length !== metadata.labels.length || scores.some((score) => !Number.isFinite(score) || score < 0 || score > 1) ||
      Math.abs(scores.reduce((total, score) => total + score, 0) - 1) > 0.001) {
    throw new Error('Model outputs did not match its probability labels.');
  }
  const chosen = scores.indexOf(Math.max(...scores));
  const predicted_class = metadata.labels[chosen];
  return {
    predicted_class,
    confidence: scores[chosen],
    is_anomalous: predicted_class !== CLEAN_CLASS && scores[chosen] >= PLOT_FLAG_THRESHOLD,
  };
}
