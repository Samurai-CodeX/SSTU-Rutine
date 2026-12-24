# Live sync

## Working now

The desktop app keeps its SQLite database on this computer. Windows and app
instances using that same file receive committed changes through:

- SQLAlchemy commit notifications, queued onto each window's Qt thread.
- Native notifications for the database, its WAL file and parent directory.
- A 250 ms read-only fallback check when native notifications are unavailable.

Changes to routine layouts, publication and academic data refresh dependent
views. Changes outside the tracked academic tables are also detected through
SQLite's data version. Duplicate notifications are combined; failed transactions
do not publish an update. Existing selection, unsaved forms and drag protection
remain in place. Refresh timing still depends on the event loop and OS delivery.

## Cross-device backend: not connected yet

Independent computers currently have independent local databases. The changes
above do not replicate data between them. Supabase has been proposed as the
shared backend; its account/project connection is required before deployment
and remote integration can proceed.

The remaining work is to:

1. Select the connected account's project and prepare a backed-up import of the
   existing academic records, preserving references and explicit assignments.
2. Configure shared authentication and server-enforced Admin/Teacher permissions.
   Password hashes, session tokens and service credentials must not be replicated
   as ordinary application data.
3. Route mutations through authenticated server transactions. Validate schedule
   conflicts on the server and reject stale revisions with a useful retry message.
4. Subscribe clients to authorized Realtime changes, then fetch committed state
   and reuse the desktop refresh path. Reconnect must fetch missed changes.
5. Display connection/save status accurately. A local save must not be labelled
   cloud-synced until the server acknowledges it.
6. Test separate devices, simultaneous edits, permission boundaries, network loss
   and reconnect before enabling remote sync for normal use.

Provider references: [Postgres Changes](https://supabase.com/docs/guides/realtime/postgres-changes)
and [Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security).
