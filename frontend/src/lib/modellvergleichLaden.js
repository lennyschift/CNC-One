// 3D-Vergleich starten: beide STEP-Dateien laden und im eigenen Worker fein vernetzen und vergleichen (vergleichWorker.js).
// Je Dateipaar wird das Ergebnis gemerkt (zweites Öffnen ist sofort da).
const cache = new Map();

async function holen(url) {
  const r = await fetch(url, { credentials: 'same-origin' });
  if (!r.ok) throw new Error(`Das 3D-Modell ließ sich nicht laden (${r.status}).`);
  return r.arrayBuffer();
}

export function modelleVergleichenIm(altUrl, neuUrl, { stand = () => {} } = {}) {
  const key = `${altUrl}|${neuUrl}`;
  if (cache.has(key)) return cache.get(key);
  const p = (async () => {
    stand('laedt');
    const [alt, neu] = await Promise.all([holen(altUrl), holen(neuUrl)]);
    stand('vernetzt');
    const worker = new Worker(new URL('./vergleichWorker.js', import.meta.url), { type: 'module' });
    try {
      return await new Promise((resolve, reject) => {
        worker.onmessage = (e) => {
          if (e.data.stand) { stand(e.data.stand); return; }
          if (e.data.fehler) reject(new Error(e.data.fehler));
          else resolve(e.data);
        };
        worker.onerror = (e) => reject(new Error(e.message || 'Der 3D-Vergleich ist abgebrochen (zu wenig Speicher?).'));
        worker.postMessage({ alt, neu }, [alt, neu]);
      });
    } finally {
      worker.terminate();
    }
  })();
  cache.set(key, p);
  p.catch(() => cache.delete(key));
  return p;
}
