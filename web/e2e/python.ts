import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

export const ROOT = fileURLToPath(new URL('../..', import.meta.url))
export const API_PORT = 8100
export const WEB_PORT = 3100

/** The backend's virtual environment, or else the Python on the path, as in CI. */
export const PYTHON =
  ['.venv/Scripts/python.exe', '.venv/bin/python'].map((path) => ROOT + path).find(existsSync) ??
  'python'

export const DATABASE_ENV = {
  APP_ENV: 'development',
  MIGRATION_DATABASE_URL: 'postgresql+psycopg://dental:dental@127.0.0.1:5432/dental_e2e',
}
