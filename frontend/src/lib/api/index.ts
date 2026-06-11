// ─── API barrel — re-exports everything so components can import from '@/lib/api'
// e.g.:  import { listDatabases, chatQueryStream } from '@/lib/api'

export * from './auth';
export * from './chat';
export * from './database';
export * from './history';
export * from './settings';
export * from './dashboard';
