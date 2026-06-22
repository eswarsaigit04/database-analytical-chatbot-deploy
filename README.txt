====================================================================
  DATABASE ANALYTICS CHATBOT
  A natural language interface for your databases
====================================================================

ABOUT

Most teams have data sitting in databases that they can't easily
explore because they don't know SQL or don't have a BI tool set up.
This app bridges that gap.

You connect your database -- PostgreSQL, MySQL, SQLite, or Oracle --
and just ask questions in plain English. The app figures out what
you're asking, writes the SQL, runs it against your database, and
gives you back a clean answer or a chart. No SQL knowledge needed,
no schema memorization required.

Under the hood, every question goes through a 10-step AI agent
pipeline. Each step is handled by a dedicated LLM agent: one
understands your intent, one retrieves the relevant tables from
a vector store, one generates SQL, another critiques and fixes it,
and so on. The pipeline is designed so that even complex multi-part
questions get broken down and answered correctly.

The app is built for teams. Each organization gets its own isolated
workspace -- databases, conversations, and settings are scoped to
your org. Multiple users in the same org share the same connected
databases and dashboard.

--------------------------------------------------------------------
FEATURES
--------------------------------------------------------------------

1.  Chat Interface
      - Ask questions in plain English via a streaming chat window
      - Responses stream live as each pipeline step runs
      - Step-by-step progress indicators show which agent is working

2.  AI Query Pipeline
      - 10 specialized LLM agents handle every question end to end
      - Classifies intent, rewrites query, retrieves schema, generates SQL
      - Critiques and retries SQL if results don't match intent
      - Returns a natural language summary or a Plotly chart

3.  Database Registration
      - 4-step wizard: pick type, enter credentials, test, confirm
      - Supports PostgreSQL, MySQL, SQLite, and Oracle
      - Credentials encrypted at rest
      - Background pipeline indexes all tables and columns into a vector store
      - User can select specific schema after Conect

4.  Smart Schema Sync
      - Diffs live schema vs indexed schema on demand
      - Only re-processes new or changed tables
      - Full reset available for a clean re-index

5.  Dynamic Dashboard
      - Auto-generated KPI cards and charts from your schema
      - Live refresh/Static switch
      - Category filters to slice data on the fly

6.  KPI Review System
      - Review each auto-generated KPI widget before it goes live
      - Approve or reject individual widgets
      - Rejected KPIs tracked in a separate tab

7.  Schema Browser
      - Browse all indexed tables and columns
      - See column types, descriptions, PKs, and foreign keys
      - Trigger smart sync or full reset from this page

8.  Chat History
      - Every conversation is saved automatically
      - Reopen past chats with answers, tables, and charts intact
      - Nothing is lost between sessions

9.  Semantic Cache
      - Similar questions skip the pipeline and return instantly
      - Cache hit rate and entry count visible per database
      - Manually invalidate cache when data changes

10. Organization Settings - (Need To be tested and improved as per requirements)
      - Answer format: bullets, paragraph, or table
      - Row limit to cap large result sets
      - Custom instructions injected into every LLM prompt
      - Configurable embedding model and reranker model

11. Notifications
      - In-app bell for pipeline events and sync completions
      - Alerts surface without interrupting the current workflow

12. Auth (SuperTokens)
      - Email and password signup and login
      - JWT sessions with 30-day expiry
      - All routes protected, org data fully isolated

13. Follow-up Questions
      - 3 suggested follow-up questions appear after each AI answer
      - Shown as clickable chips -- tap to send instantly
      - Only shown on the latest message, older responses stay clean

--------------------------------------------------------------------
UPDATES  --  v1.1
--------------------------------------------------------------------

Follow-up Agent (New): Added a dedicated agent that generates 3
  context-aware follow-up question suggestions after every AI answer.
  Questions appear as clickable chips below the latest response only.

Message Bubble -- Follow-up Chips (New): The MessageBubble component
  now renders follow-up question chips and fires the selected question
  back into the chat input automatically.

Chat Types (Upgrade): The Message type now includes a
  follow_up_questions field so the chat history can persist and
  re-render suggested questions correctly.

Chat API (Upgrade): The streaming chat API now surfaces
  follow_up_questions from the final SSE event and maps them onto
  the assistant message.

Orchestrator (Upgrade): The pipeline now calls the FollowUpAgent as
  a final step and attaches the suggestions to the result payload.

LLM Config (Upgrade): Agent model routing config updated to include
  the follow-up agent model assignment.

