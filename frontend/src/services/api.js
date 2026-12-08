async function fetchLocal(path, data, headers = {}) {
  const options = {
    method: data === undefined ? 'GET' : 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { Accept: 'application/json', ...headers },
    signal: AbortSignal.timeout(12000),
  };
  if (data !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.headers['X-LiveAssist'] = '1';
    options.body = JSON.stringify(data);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Could not reach the local service. Keep the Live Assist server window open and try again.');
  }
  if (!response.ok && response.status !== 304) {
    const result = await response.json().catch(() => ({}));
    const reason = typeof result.error === 'string' ? result.error : result.message;
    const error = new Error(reason || (response.status === 403
      ? 'Open the current link printed by the local launcher to reconnect.'
      : 'The local service could not complete that action.'));
    error.status = response.status;
    throw error;
  }
  return response;
}

export async function request(path, data) {
  return (await fetchLocal(path, data)).json();
}

export async function requestLive(etag) {
  const response = await fetchLocal('/api/live', undefined, etag ? { 'If-None-Match': etag } : {});
  if (response.status === 304) return null;
  return { live: await response.json(), etag: response.headers.get('ETag') };
}
