# Frontend — Folder Structure & File Reference

**Stack:** Next.js 16 · React 19 · TypeScript · Tailwind CSS · framer-motion · lucide-react  
**Entry point:** `npm run dev` (dev) · `npm run build && npm start` (prod)  
**API base:** Configures against the backend at `http://localhost:5000` (or `NEXT_PUBLIC_API_URL`)

---

## Folder Tree

```
frontend/
├── package.json
├── tsconfig.json
├── next.config.ts
├── eslint.config.mjs
└── src/
    ├── app/
    │   ├── layout.tsx
    │   ├── page.tsx
    │   ├── globals.css
    │   ├── databases/
    │   │   └── page.tsx
    │   ├── schema/
    │   │   └── page.tsx
    │   ├── settings/
    │   │   └── page.tsx
    │   ├── login/
    │   │   └── page.tsx
    │   └── signup/
    │       └── page.tsx
    │
    ├── components/
    │   ├── chat/
    │   │   └── ChatInterface.tsx
    │   ├── database/
    │   │   └── RegisterWizard.tsx
    │   ├── layout/
    │   │   ├── Sidebar.tsx
    │   │   └── ChatHistory.tsx
    │   └── shared/
    │       └── AuthGuard.tsx
    │
    ├── context/
    │   ├── AppContext.tsx
    │   └── AuthContext.tsx
    │
    └── lib/
        ├── api/
        │   ├── index.ts
        │   ├── auth.ts
        │   ├── chat.ts
        │   ├── database.ts
        │   ├── history.ts
        │   └── settings.ts
        └── types/
            └── index.ts
```

---

## Config Files

### `package.json`

npm project config with scripts and dependencies.

**Scripts:**

| Script | Command | Purpose |
|---|---|---|
| `dev` | `next dev` | Starts local dev server with hot reload on `http://localhost:3000` |
| `build` | `next build` | Compiles production bundle |
| `start` | `next start` | Serves the production build |
| `lint` | `eslint` | Runs ESLint checks |

**Key dependencies:**

| Package | Version | Purpose |
|---|---|---|
| `next` | 16.2.4 | React framework with App Router, SSR, file-based routing |
| `react` / `react-dom` | 19.2.4 | UI library |
| `framer-motion` | ^12.38.0 | Animations (message entrance, sidebar transitions) |
| `lucide-react` | ^1.11.0 | Icon set (Send, Database, Settings, etc.) |
| `react-markdown` | ^10.1.0 | Renders LLM markdown responses as HTML |
| `remark-gfm` | ^4.0.1 | GitHub Flavored Markdown support (tables, strikethrough) |

### `tsconfig.json`

TypeScript compiler config. Important settings:

- `"strict": true` — full strict type checking.
- `"paths": { "@/*": ["./src/*"] }` — `@/` is an alias for `src/`, so components import as `@/components/layout/Sidebar` etc.
- `"moduleResolution": "bundler"` — uses Next.js bundler resolution (not Node.js).

### `next.config.ts`

Next.js configuration file. Currently empty (uses all defaults). Add image domains, redirects, environment variables, or custom webpack config here when needed.

### `eslint.config.mjs`

ESLint configuration using the flat config format. Extends `eslint-config-next/core-web-vitals` (performance and accessibility rules) and `eslint-config-next/typescript` (TypeScript-specific rules).

---

## `src/app/` — Pages (Next.js App Router)

All pages use the App Router (`app/` directory). Each `page.tsx` file is a server component by default; client-side interactivity uses `"use client"` at the top of the file.

### `layout.tsx`

**Root layout** — wraps every page in the app.

- Renders the `<html>` and `<body>` tags.
- Wraps children with `AuthContext` and `AppContext` providers so all pages have access to auth state and active database state.
- Sets the default font and basic body styles.

### `globals.css`

Global stylesheet loaded once in `layout.tsx`.

- Tailwind CSS base, components, and utilities imports.
- Custom CSS variables for the colour palette.
- Custom scrollbar styling.
- Any global resets or base element styles.

### `page.tsx` → Route: `/`

**Main chat page** — the default view after login.

- Protected by `AuthGuard` (redirects to `/login` if not authenticated).
- Renders a two-column layout: `Sidebar` on the left, `ChatInterface` filling the rest.
- Manages a chart expand/collapse overlay: when the user clicks "expand" on a Plotly chart, this page renders it full-screen with a close button.
- Passes `onExpandChart` and `onCloseChart` callbacks down to `ChatInterface`.

### `databases/page.tsx` → Route: `/databases`

**Database management page.**

- Protected by `AuthGuard`.
- Renders `Sidebar` and a main panel.
- Fetches and lists all registered databases via `listDatabases()` — shows display name, DB type, sync status badge (syncing / synced / error), and last synced timestamp.
- "Add Database" button opens the `RegisterWizard` modal.
- "Sync" button triggers a smart sync for a selected DB.
- "Reset" button wipes and rebuilds the vector store for a DB.
- Polls `getSyncStatus()` while a sync is in progress.

### `schema/page.tsx` → Route: `/schema`

**Schema browser page.**

- Protected by `AuthGuard`.
- Fetches indexed table metadata via `inspectSchema()`.
- Renders a searchable/filterable list of tables with expandable column details (name, type, nullable, FK references, description, unique values).
- Useful for debugging what the vector store knows about a database.

### `settings/page.tsx` → Route: `/settings`

**Org personalisation settings page.**

- Protected by `AuthGuard`.
- Loads current settings via `getOrgSettings()`.
- Form fields for:
  - **Row limit** — cap SQL result rows (e.g. 100)
  - **Answer format** — Bullets / Paragraph / Table
  - **Custom instructions** — freeform text injected into every LLM prompt
  - **Vector DB** — ChromaDB / Qdrant / Milvus
  - **Embedding model** — MiniLM / BGE-large / Nomic
  - **Reranker model** — BGE / Jina
- Saves via `updateOrgSettings()` on form submit.

### `login/page.tsx` → Route: `/login`

**Login page.**

- Not protected (accessible without auth).
- Email + password form.
- On submit: calls `authLogin()` → stores token in `AuthContext` → redirects to `/`.
- Shows error messages for invalid credentials.
- Link to `/signup`.

### `signup/page.tsx` → Route: `/signup`

**Signup page.**

- Not protected.
- Fields: name, email, password, organisation name.
- On submit: calls `authSignup()` → auto-logs in → redirects to `/databases` to register first DB.
- Shows validation errors (min 8-char password, email format, etc.).

---

## `src/components/`

### `components/chat/`

#### `ChatInterface.tsx`

**The core chat component.** Database-only — all KB/file-attachment/web-search code has been removed.

**State managed inside this component:**

| State | Purpose |
|---|---|
| `messages` | Full list of chat turns (user + assistant) |
| `input` | Current text in the input box |
| `isStreaming` | True while SSE stream is open |
| `activeDb` | The selected database (from `AppContext`) |
| `conversationId` | Current conversation UUID |
| `progressSteps` | Pipeline steps received via SSE (for the step indicator UI) |

**Major internal sub-components (defined inline):**

| Name | What it renders |
|---|---|
| `WelcomeScreen` | Shown when there are no messages. Logo, tagline, and example prompts to click. |
| `DBSelector` | Popup for selecting the active database from the registered list. |
| `MessageBubble` | Renders one chat turn. User messages show plain text. Assistant messages show markdown, SQL toggle, DataTable, and charts. |
| `DataTable` | Renders SQL result rows as a table with column headers and CSV export button. |
| `ThinkingIndicator` | Animated dots shown while the pipeline is running. |
| `ProgressSteps` | Step-by-step pipeline progress indicators (classify → SQL → execute → summarise) shown during streaming. |
| `MessageActions` | Copy, regenerate, and feedback buttons on assistant messages. |

**Chat flow:**
1. User types query and presses Enter or the Send button.
2. `handleSend()` calls `chatQueryStream()` which opens an SSE connection to `/query/stream`.
3. `"progress"` events update the `progressSteps` state → UI shows live pipeline steps.
4. `"final"` event arrives → full result rendered (answer text via `react-markdown`, SQL toggle, DataTable, Plotly charts).
5. Message is added to the list and persisted via `history.ts` on the backend.

---

### `components/database/`

#### `RegisterWizard.tsx`

4-step modal wizard for registering a new database.

| Step | What happens |
|---|---|
| **Step 1 — Choose type** | User selects the database type: PostgreSQL, MySQL, Oracle, or SQLite. Icon grid layout. |
| **Step 2 — Credentials** | Form for host, port, database name, schema name, username, password, SSL toggle. |
| **Step 3 — Test & Pick Schema** | Calls `testConnection()` → shows success/error. On success, calls `getSchemas()` and renders a dropdown of available schemas. |
| **Step 4 — Confirm** | Calls `registerDatabase()` → starts metadata pipeline. Polls `getSyncStatus()` every 2 seconds and shows a progress bar until `status === "synced"`. |

On completion, the parent page refreshes the database list and the new DB becomes selectable.

---

### `components/layout/`

#### `Sidebar.tsx`

Left navigation sidebar.

**Contents (top to bottom):**
- App logo and name.
- Navigation links: Chat (`/`), Databases (`/databases`), Schema (`/schema`), Settings (`/settings`). Active link is highlighted.
- Active database indicator — shows the currently selected DB name (from `AppContext`). Clicking opens the DB selector.
- `ChatHistory` component embedded in the lower half for quick access to past conversations.

On small screens: collapses to icon-only mode or slides out as a drawer (framer-motion animation).

Imports `ChatHistory` from the same `layout/` folder as a relative import.

#### `ChatHistory.tsx`

Scrollable list of past chat conversations.

- Calls `listChats()` on mount and whenever a new conversation is created.
- Each item shows: conversation title, relative timestamp ("2h ago"), and message count.
- **Rename:** click the pencil icon → inline text input → blur or Enter → calls `renameChat()`.
- **Delete:** click the trash icon → confirmation → calls `deleteChat()`.
- **Load:** clicking a conversation item calls `getChat()` and passes the messages back to `ChatInterface` via a callback prop.
- Active conversation is highlighted.

---

### `components/shared/`

#### `AuthGuard.tsx`

Higher-order component that protects pages from unauthenticated access.

- Reads `user` from `AuthContext`.
- If `user` is null and auth check is complete, calls `router.push('/login')`.
- While auth state is loading, renders a full-screen spinner.
- If authenticated, renders `children`.

Usage in pages:
```tsx
export default function ProtectedPage() {
  return <AuthGuard><PageContent /></AuthGuard>
}
```

---

## `src/context/`

### `AppContext.tsx`

Global application state for UI-level concerns.

**State provided:**

| Value | Type | Purpose |
|---|---|---|
| `activeDb` | `DatabaseRecord \| null` | The database currently selected for chat queries |
| `setActiveDb` | `(db) => void` | Setter — called when user picks a DB from the selector |

Used by `Sidebar.tsx` (to display the active DB name), `ChatInterface.tsx` (to send `db_id` with every query), and `databases/page.tsx` (to auto-select a DB after registration).

### `AuthContext.tsx`

Authentication state and helpers.

**State provided:**

| Value | Type | Purpose |
|---|---|---|
| `user` | `AuthUser \| null` | Decoded user profile from JWT (`user_id`, `name`, `email`, `org_id`, `org_name`) |
| `token` | `string \| null` | Raw JWT string |
| `isLoading` | `boolean` | True during initial token validation on page load |
| `login(user, token)` | function | Stores user + token in state and `localStorage` |
| `logout()` | function | Clears state + `localStorage`, redirects to `/login` |
| `authFetch(url, options)` | function | `fetch()` wrapper that auto-attaches `Authorization: Bearer <token>` header |

On mount, reads `token` from `localStorage` and calls `authMe()` to validate it. If invalid/expired, clears the stored token.

---

## `src/lib/api/`

Centralised HTTP client, split into domain-specific files. All API calls go through `AuthContext.authFetch()` for automatic Bearer token attachment.

**Import pattern for components:**
```ts
import { listDatabases, chatQueryStream } from '@/lib/api'
```
All functions are accessible from the barrel `index.ts`.

---

### `index.ts`

Barrel re-export file.

```ts
export * from './auth'
export * from './chat'
export * from './database'
export * from './history'
export * from './settings'
```

Means any component can `import { anything } from '@/lib/api'` and it works.

---

### `auth.ts`

Authentication API calls.

| Function | HTTP call | Returns |
|---|---|---|
| `authSignup(name, email, password, orgName)` | `POST /api/auth/signup` | `{ token, user: AuthUser }` |
| `authLogin(email, password)` | `POST /api/auth/login` | `{ token, user: AuthUser }` |
| `authMe(token)` | `GET /api/auth/me` | `{ user: AuthUser }` |

**Types defined here:** `AuthUser`, `AuthResponse`.

---

### `chat.ts`

Database chat and schema management API calls.

| Function | HTTP call | Returns |
|---|---|---|
| `chatQuery(payload)` | `POST /query` | Full `QueryResult` (blocking) |
| `chatQueryStream(payload, onEvent)` | `POST /query/stream` (SSE) | EventSource — calls `onEvent` for each SSE message |
| `syncSchema(orgId, dbId)` | `POST /sync-schema` | `{ success, message }` |
| `resetSchema(orgId, dbId)` | `POST /reset-schema` | `{ success, message }` |
| `inspectSchema(orgId, dbId)` | `GET /inspect-schema` | `{ tables: TableMeta[] }` |

**`chatQueryStream` SSE event types:**

| `type` field | Data fields | When |
|---|---|---|
| `"open"` | — | Connection established |
| `"progress"` | `step`, `label`, `status` | Pipeline step started/completed/retried |
| `"final"` | `result: QueryResult` | Pipeline complete, full answer ready |
| `"error"` | `message` | Pipeline threw an error |
| `"done"` | — | Stream closed |

**`QueryResult` shape:**
```ts
{
  answer: string
  sql?: string
  data?: Record<string, unknown>[]
  query_type: "SIMPLE_QA" | "ANALYSIS" | "GREET" | "ERROR" | "NO_SCHEMA"
  visualizations?: string[]    // Plotly HTML strings
  understanding?: object
  cache_hit?: boolean
  conversation_id?: string
}
```

**Types defined here:** `StreamEvent`, `QueryResult`, `QueryPayload`.

---

### `database.ts`

Database registration and management API calls.

| Function | HTTP call | Returns |
|---|---|---|
| `listDatabases(orgId)` | `GET /api/db/list` | `DatabaseRecord[]` |
| `testConnection(credentials)` | `POST /api/db/test-connection` | `{ success, message? }` |
| `getSchemas(credentials)` | `POST /api/db/get-schemas` | `{ schemas: string[] }` |
| `registerDatabase(config)` | `POST /api/db/register` | `{ db_id, status }` |
| `getSyncStatus(dbId)` | `GET /api/db/sync-status?db_id=` | `SyncStatus` |
| `smartSync(dbId, orgId)` | `POST /api/db/sync` | `{ success, status }` |
| `resetDatabase(dbId, orgId)` | `POST /api/db/reset` | `{ success, message }` |

**`DatabaseRecord` shape:**
```ts
{
  db_id: string
  display_name: string
  db_type: "postgresql" | "mysql" | "oracle" | "sqlite"
  host: string
  port: number
  database_name: string
  schema_name: string
  sync_status: "syncing" | "synced" | "error" | null
  last_synced_at: string | null
  created_at: string
}
```

**`SyncStatus` shape:**
```ts
{
  status: "syncing" | "synced" | "error"
  progress: number          // 0–100
  current_table: string
  total_tables: number
  error?: string
}
```

**Types defined here:** `DatabaseRecord`, `DBCredentials`, `SyncStatus`.

---

### `history.ts`

Chat conversation CRUD API calls.

| Function | HTTP call | Returns |
|---|---|---|
| `listChats()` | `GET /api/chats` | `ChatConversation[]` |
| `createChat(dbId?, title?)` | `POST /api/chats` | `ChatConversation` |
| `getChat(conversationId)` | `GET /api/chats/<id>` | `{ conversation, messages: ChatMessage[] }` |
| `renameChat(conversationId, title)` | `PATCH /api/chats/<id>` | `{ success }` |
| `deleteChat(conversationId)` | `DELETE /api/chats/<id>` | `{ success }` |

**`ChatConversation` shape:**
```ts
{
  conversation_id: string
  org_id: string
  user_id: string
  db_id: string | null
  title: string
  created_at: string
  updated_at: string
  message_count: number
}
```

**`ChatMessage` shape:**
```ts
{
  message_id: string
  role: "user" | "assistant"
  content: string
  sql?: string
  query_type?: string
  understanding?: object
  data?: Record<string, unknown>[]
  charts?: string[]
  is_error: boolean
  created_at: string
}
```

**Types defined here:** `ChatConversation`, `ChatMessage`.

---

### `settings.ts`

Org settings API calls.

| Function | HTTP call | Returns |
|---|---|---|
| `getOrgSettings()` | `GET /api/org/settings` | `OrgSettings` |
| `updateOrgSettings(settings)` | `POST /api/org/settings` | `{ success, settings }` |

**`OrgSettings` shape:**
```ts
{
  row_limit?: number | null
  answer_format?: "bullets" | "paragraph" | "table" | null
  custom_instructions?: string | null
  rag_chunking_strategy?: string
  vector_db?: string
  reranker_model?: string
  embedding_model?: string
}
```

**Types defined here:** `OrgSettings`, `OrgSettingsResponse`.

---

## `src/lib/types/`

### `types/index.ts`

Consolidated TypeScript type definitions shared across the codebase. All domain-specific types (like `QueryResult`) are also exported here for reference, even though they originate in their respective `lib/api/*.ts` files.

Key types:

```ts
AuthUser          // user_id, name, email, org_id, org_name
DatabaseRecord    // full DB config + sync status
DBCredentials     // form input shape for registration
SyncStatus        // progress polling response
ChatConversation  // conversation metadata + message count
ChatMessage       // one turn with SQL/data/charts
OrgSettings       // org personalisation preferences
StreamEvent       // SSE event shape from /query/stream
QueryResult       // final result from the pipeline
```

---

## Component Dependency Map

```
app/layout.tsx
  └── AuthContext  (provides user, token, login, logout, authFetch)
  └── AppContext   (provides activeDb, setActiveDb)

app/page.tsx
  ├── AuthGuard
  ├── components/layout/Sidebar
  │     └── components/layout/ChatHistory
  └── components/chat/ChatInterface
        ├── lib/api/chat.ts       (chatQueryStream)
        ├── lib/api/database.ts   (listDatabases)
        ├── lib/api/history.ts    (listChats, getChat, createChat)
        └── context/AppContext    (activeDb)

app/databases/page.tsx
  ├── AuthGuard
  ├── components/layout/Sidebar
  ├── components/database/RegisterWizard
  │     └── lib/api/database.ts  (testConnection, getSchemas, registerDatabase, getSyncStatus)
  └── lib/api/database.ts        (listDatabases, smartSync, resetDatabase)

app/schema/page.tsx
  ├── AuthGuard
  ├── components/layout/Sidebar
  └── lib/api/chat.ts            (inspectSchema)

app/settings/page.tsx
  ├── AuthGuard
  ├── components/layout/Sidebar
  └── lib/api/settings.ts        (getOrgSettings, updateOrgSettings)

app/login/page.tsx
  └── lib/api/auth.ts            (authLogin)
  └── context/AuthContext        (login)

app/signup/page.tsx
  └── lib/api/auth.ts            (authSignup)
  └── context/AuthContext        (login)
```
