import { useState } from 'react';
import { active, api, ApiError, usePoll } from './api';

const VARIANTS = [
  ['baseline', 'Direct'],
  ['labeled_direct', 'Direct with value labels'],
  ['threshold_line', 'Direct with cutoff line'],
  ['extract_compare', 'Value extraction + Python'],
] as const;

type Variant = typeof VARIANTS[number][0];
type Observation = { slot: number; prediction: boolean | null; extracted_value: number | null };
type Check = {
  case: string;
  variant: Variant;
  cutoff: number;
  expected_value: number;
  expected_answer: boolean;
  observations: Observation[];
  verdict: string;
};
type Study = {
  status: string;
  budget: { used: number; cap: number };
  checks?: Check[];
  matched_cases?: string[];
  matched_correct?: Partial<Record<Variant, number>>;
  blocked?: string | null;
  error?: { message: string };
};

const storageKey = 'counterfact-threshold-study';

export default function ThresholdStudy({
  connected, keyPresent, epoch, fail,
}: {
  connected: boolean;
  keyPresent: boolean;
  epoch: number;
  fail: (error: ApiError) => void;
}) {
  const [jobId, setJobId] = useState(() => sessionStorage.getItem(storageKey));
  const [caseSet, setCaseSet] = useState('boundary');
  const [cap, setCap] = useState('48');
  const [selected, setSelected] = useState<Variant[]>(['baseline', 'extract_compare']);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [refresh, setRefresh] = useState(0);
  const path = jobId ? '/api/threshold-studies/' + jobId : null;
  const study = usePoll<Study>(path, connected, epoch + refresh, fail);
  const running = active(study.data?.status);
  const capNumber = Number(cap);
  const validCap = Number.isInteger(capNumber) && capNumber >= 1 && capNumber <= 120;
  const ready = connected && keyPresent && !busy && !running && validCap
    && (!jobId || study.data !== null || study.error !== null);

  async function submit(mode: 'start' | 'resume' | 'cancel') {
    setBusy(true);
    setMessage('');
    try {
      if (mode === 'cancel' && path) {
        await api(path + '/cancel', {});
        setRefresh(value => value + 1);
        return;
      }
      const result = mode === 'resume' && path
        ? await api<{ job_id: string }>(path + '/resume', { cap: capNumber })
        : await api<{ job_id: string }>('/api/threshold-studies', {
          case_set: caseSet, variants: selected, cap: capNumber,
        });
      sessionStorage.setItem(storageKey, result.job_id);
      setJobId(result.job_id);
    } catch (error) {
      const failure = error as ApiError;
      setMessage(failure.message);
      fail(failure);
    } finally {
      setBusy(false);
    }
  }

  const errorMessage = message || study.error?.message || study.data?.error?.message;
  const checks = study.data?.checks ?? [];
  const matchedTotal = (study.data?.matched_cases?.length ?? 0) * 3;
  return <section aria-labelledby="threshold-study-title">
    <div className="section-heading"><div>
      <h2 id="threshold-study-title">Threshold study</h2>
      <p>Compare direct answers with reading a labeled value and applying the cutoff in Python.</p>
    </div></div>
    <form onSubmit={e => { e.preventDefault(); void submit('start'); }}>
      <div className="form-grid">
        <label>Chart set<select value={caseSet} onChange={e => setCaseSet(e.target.value)}>
          <option value="boundary">Below, equal, and above</option>
          <option value="challenge">Challenge set with varied precision</option>
          <option value="regression">Original regression pair</option>
        </select></label>
        <label>Attempt budget<input type="number" min="1" max="120" value={cap}
          onChange={e => setCap(e.target.value)} aria-invalid={!validCap} /></label>
      </div>
      <fieldset className="study-variants">
        <legend>Methods</legend>
        {VARIANTS.map(([id, label]) => <label key={id} className="checkbox">
          <input type="checkbox" checked={selected.includes(id)}
            onChange={e => setSelected(e.target.checked ? [...selected, id] : selected.filter(v => v !== id))} />
          {label}
        </label>)}
      </fieldset>
      <div className="actions">
        <button disabled={!ready || selected.length === 0} type="submit">Start threshold study</button>
        {study.data && study.data.status !== 'completed' && !running &&
          <button className="secondary" disabled={!ready} type="button"
            onClick={() => void submit('resume')}>Resume missing checks</button>}
        {running && <button className="secondary" type="button" disabled={!connected || busy}
          onClick={() => void submit('cancel')}>Cancel study</button>}
      </div>
    </form>
    {!keyPresent && <p className="reason">Set the backend Gemma key to run or resume a study.</p>}
    {errorMessage && <p className="error" role="alert">{errorMessage}</p>}
    {study.loading && !study.data && <p role="status">Loading threshold study…</p>}
    {study.data && <p role="status">
      {study.data.status} · {study.data.budget.used}/{study.data.budget.cap} attempts this run
      {study.data.matched_cases !== undefined && <> · {study.data.matched_cases.length} fully compared charts</>}
      {study.data.blocked && <> · {study.data.blocked.replaceAll('_', ' ')}</>}
    </p>}
    {matchedTotal > 0 && <div className="metrics" aria-label="Accuracy on fully compared charts">
      {VARIANTS.map(([id, label]) => {
        const correct = study.data?.matched_correct?.[id];
        return correct === undefined ? null : <div key={id}>
          <small>{label} · matched accuracy</small><strong>{correct}/{matchedTotal} correct</strong>
        </div>;
      })}
    </div>}
    {checks.length > 0 && <div className="table-wrap"><table>
      <caption>Responses and values for each chart and method</caption>
      <thead><tr><th>Chart</th><th>Method</th><th>Cutoff</th><th>Reference</th><th>Values read</th>
        <th>Answers</th><th>Verdict</th></tr></thead>
      <tbody>{checks.map(check => <tr key={check.case + '/' + check.variant}>
        <td>{check.case}</td>
        <td>{VARIANTS.find(([id]) => id === check.variant)?.[1]}</td>
        <td>{check.cutoff}</td>
        <td>{check.expected_answer ? 'Yes' : 'No'}<small>Value {check.expected_value}</small></td>
        <td>{check.variant === 'extract_compare'
          ? check.observations.map(row => row.extracted_value ?? 'invalid').join(', ') || 'None'
          : '—'}</td>
        <td>{check.observations.map(row => row.prediction === null ? 'Invalid' : row.prediction ? 'Yes' : 'No')
          .join(', ') || 'None'}</td>
        <td>{check.verdict}<small>{check.observations.length}/3 acquired</small></td>
      </tr>)}</tbody>
    </table></div>}
  </section>;
}
