package com.resiltrace.offlinenotes

import com.resiltrace.offlinenotes.data.DebugBugToggle
import com.resiltrace.offlinenotes.data.NotesDatabase
import dev.resiltrace.probe.ProbeSnapshot
import dev.resiltrace.probe.ResilTraceProbeProvider
import dev.resiltrace.probe.ResilTraceProbeRegistry
import dev.resiltrace.probe.StateProbeHandler

/**
 * Debug-only ContentProvider wiring Room notes & outbox tables into ResilTraceProbe.
 */
class NotesResilTraceProbeProvider : ResilTraceProbeProvider() {
    override fun onCreate(): Boolean {
        val appCtx = context?.applicationContext ?: return false
        ResilTraceProbeRegistry.handler = object : StateProbeHandler {
            override fun inspectState(clientId: String?): ProbeSnapshot {
                val db = NotesDatabase.getInstance(appCtx)
                val notes = if (clientId != null) {
                    listOfNotNull(db.noteDao().findByClientIdSync(clientId))
                } else {
                    db.noteDao().listAllSync()
                }
                val rows = notes.map {
                    mapOf(
                        "clientId" to it.clientId,
                        "title" to it.title,
                        "syncStatus" to it.syncStatus,
                        "version" to it.version,
                    )
                }
                val pending = db.outboxDao().countPendingSync()
                val failed = db.outboxDao().countFailedSync()
                return ProbeSnapshot(
                    pendingOutboxCount = pending,
                    failedOutboxCount = failed,
                    syncState = if (pending > 0) "PENDING" else "IDLE",
                    totalNotesCount = db.noteDao().listAllSync().size,
                    records = rows,
                )
            }

            override fun configureDebugMode(mode: String) {
                DebugBugToggle.bugMode = mode
            }
        }
        return true
    }
}
