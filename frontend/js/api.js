const KEY = 'research_agent_api_key';

export const getKey = () => { try { return localStorage.getItem(KEY) || ''; } catch { return ''; } };
export const setKey = (value) => {
  try { value ? localStorage.setItem(KEY, value) : localStorage.removeItem(KEY); } catch { /* storage blocked */ }
};

async function request(path, options = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (getKey()) headers['X-API-Key'] = getKey();
  const resp = await fetch(path, { ...options, headers });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    const error = new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${resp.status})`);
    error.status = resp.status;
    throw error;
  }
  return resp;
}

const json = async (path, options) => (await request(path, options)).json();

export const liveApi = {
  submit: (body) => json('research', { method: 'POST', body: JSON.stringify(body) }),
  result: (id) => json(`result/${id}`),
  session: (id) => json(`session/${encodeURIComponent(id)}`),
  diff: (topic) => json(`diff/${encodeURIComponent(topic)}`),
  pdf: async (id) => (await request(`result/${id}/pdf`)).blob(),
};

/* Open the page with ?demo to try the interface without a backend. */
export function demoApi() {
  const script = [['queued'], ['recall'], ['search'], ['summarize'], ['write', 1], ['verify'], ['write', 2], ['verify'], ['guard']];
  let step = 0;
  let topic = '';
  return {
    submit: async (body) => { step = 0; topic = body.topic; return { job_id: 'demo-job', session_id: 'demo-session' }; },
    result: async () => {
      if (step < script.length) {
        const [stage, draft] = script[step++];
        return { status: 'pending', stage, draft };
      }
      return { status: 'done', report: `# ${topic}\n\n## Executive Summary\nThis is a **sample report** shown in demo mode. Nothing was researched.\n\n## Key Findings\n- The reviewer rejected draft 1, so the writer revised it.\n- Real reports come from your deployed backend.\n\n## Conclusion\nDeploy the stack, then remove \`?demo\` from the address.` };
    },
    session: async () => ({ messages: [{ role: 'user', content: topic }] }),
    diff: async () => ({ diff: 'No previous report in demo mode.' }),
    pdf: async () => { throw new Error('PDF export needs the backend'); },
  };
}
