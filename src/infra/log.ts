/**
 * Structured logging using pino. Mirrors src/copycake/infra/log.py.
 */

import pino from 'pino';
import fs from 'fs';
import path from 'path';

let _logger: pino.Logger | null = null;

export function configureLogging(options: {
  logLevel?: string;
  logFile?: string;
  devMode?: boolean;
}): void {
  if (_logger) return;

  const { logLevel = 'info', logFile, devMode = false } = options;

  const streams: pino.StreamEntry[] = [];

  if (logFile) {
    const dir = path.dirname(logFile);
    fs.mkdirSync(dir, { recursive: true });
    streams.push({ stream: fs.createWriteStream(logFile, { flags: 'a' }) });
  }

  if (devMode) {
    streams.push({ stream: process.stderr });
  }

  if (streams.length === 0) {
    streams.push({ stream: fs.createWriteStream('/dev/null') });
  }

  _logger = pino(
    { level: logLevel },
    streams.length === 1 ? streams[0]!.stream : pino.multistream(streams),
  );
}

export function getLogger(name?: string): pino.Logger {
  if (!_logger) {
    _logger = pino({ level: 'info' }, fs.createWriteStream('/dev/null'));
  }
  return name ? _logger.child({ name }) : _logger;
}
