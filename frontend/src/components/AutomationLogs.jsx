import React, { useState, useEffect } from 'react';
import { errorMessage, getBotLogs, runLineupCheck } from '../services/api';

const LEVEL_COLORS = { SUCCESS: 'text-green-500', ERROR: 'text-red-500', WARNING: 'text-yellow-500' };

const AutomationLogs = () => {
  const [logs, setLogs] = useState(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const refresh = () => getBotLogs()
      .then((data) => { setLogs(data); setError(''); })
      .catch((e) => setError(errorMessage(e, 'Could not load the check history.')));
    refresh();
    const interval = setInterval(refresh, 30000);
    return () => clearInterval(interval);
  }, []);

  const handleManualRun = async () => {
    setRunning(true);
    setError('');
    try {
      await runLineupCheck();
      setLogs(await getBotLogs());
    } catch (e) {
      setError(errorMessage(e, 'The lineup check failed. Try again shortly.'));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="bg-gray-900 p-6 rounded-lg shadow-xl border border-gray-800">
      <h2 className="text-xl font-bold mb-4 text-white">Lineup Checks</h2>
      <button onClick={handleManualRun} disabled={running} className="mb-4 text-xs disabled:opacity-50">
        {running ? 'Checking…' : 'Check lineup now'}
      </button>
      {error && <p className="mb-3 text-sm text-red-400" role="alert">{error}</p>}
      <div className="overflow-y-auto max-h-96 space-y-2 font-mono text-sm">
        {logs?.length === 0 && <p className="text-gray-400">No checks have run yet.</p>}
        {logs?.map((log, index) => (
          <div key={index} className="border-b border-gray-800 pb-2">
            <span className="text-gray-400 mr-2">[{new Date(log.timestamp).toLocaleString()}]</span>
            <span className={`font-bold mr-2 ${LEVEL_COLORS[log.level] || 'text-blue-400'}`}>{log.level}:</span>
            <span className="text-gray-300">{log.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
};

export default AutomationLogs;
