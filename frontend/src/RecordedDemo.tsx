import { useState } from 'react';
import { api } from './api';

type RecordedChart = {
  categories: number;
  correct: number;
  incorrect: number;
  invalid_output: number;
  image_url: string;
};

type Recording = {
  model: string;
  question: string;
  expected_answer: boolean;
  original: RecordedChart;
  reduced: RecordedChart;
};

export default function RecordedDemo() {
  const [recording, setRecording] = useState<Recording | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function openRecording() {
    setLoading(true);
    setError('');
    try {
      setRecording(await api<Recording>('/api/demo/recording'));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the recording.');
    } finally {
      setLoading(false);
    }
  }

  return <div className="history">
    <button type="button" className="secondary" disabled={loading} aria-expanded={Boolean(recording)}
      onClick={() => recording ? setRecording(null) : void openRecording()}>
      {loading ? 'Verifying recording…' : recording ? 'Close recorded demo' : 'Open recorded demo'}
    </button>
    {error && <p className="error" role="alert">{error}</p>}
    {recording && <div aria-label="Recorded demo" role="region">
      <h3>Recorded threshold failure</h3>
      <p>{recording.question} Expected answer: <strong>{recording.expected_answer ? 'Yes' : 'No'}</strong>.</p>
      <div className="pair">{(['original', 'reduced'] as const).map(side => {
        const chart = recording[side];
        const total = chart.correct + chart.incorrect + chart.invalid_output;
        return <figure key={side}>
          <img src={chart.image_url} alt={`${side} threshold chart with ${chart.categories} bars`} />
          <figcaption>{chart.categories} bars · {chart.incorrect}/{total} archived answers incorrect</figcaption>
        </figure>;
      })}</div>
      <small>Verified local recording · {recording.model} · zero inference requests</small>
    </div>}
  </div>;
}
