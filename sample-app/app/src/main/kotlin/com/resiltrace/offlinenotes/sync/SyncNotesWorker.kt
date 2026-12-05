package com.resiltrace.offlinenotes.sync

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.resiltrace.offlinenotes.data.DebugBugToggle
import com.resiltrace.offlinenotes.data.NotesDatabase
import com.resiltrace.offlinenotes.data.SyncStatus
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

class SyncNotesWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    private val client = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .build()

    override suspend fun doWork(): Result {
        val db = NotesDatabase.getInstance(applicationContext)
        val pending = db.outboxDao().getPending()
        if (pending.isEmpty()) {
            return Result.success()
        }

        var shouldRetry = false
        for (entry in pending) {
            val note = db.noteDao().findByClientIdSync(entry.noteClientId)
            if (note == null) {
                db.outboxDao().deleteById(entry.id)
                continue
            }

            val payload = JSONObject()
                .put("client_id", note.clientId)
                .put("title", note.title)
                .put("body", note.body)
                .put("version", note.version)
                .toString()

            val reqBuilder = Request.Builder()
                .url("http://10.0.2.2:8787/notes")
                .post(payload.toRequestBody("application/json".toMediaType()))

            if (DebugBugToggle.bugMode != "duplicate_on_retry") {
                reqBuilder.header("Idempotency-Key", note.clientId)
            }

            try {
                client.newCall(reqBuilder.build()).execute().use { resp ->
                    if (resp.isSuccessful) {
                        db.noteDao().updateSyncStatus(note.clientId, SyncStatus.SYNCED)
                        db.outboxDao().deleteById(entry.id)
                    } else {
                        handleFailure(db, entry.id, note.clientId, "HTTP ${resp.code}")
                        shouldRetry = true
                    }
                }
            } catch (ioe: IOException) {
                handleFailure(db, entry.id, note.clientId, ioe.message ?: "network error")
                shouldRetry = true
            }
        }

        return if (shouldRetry) Result.retry() else Result.success()
    }

    private suspend fun handleFailure(
        db: NotesDatabase,
        outboxId: Long,
        clientId: String,
        error: String,
    ) {
        if (DebugBugToggle.bugMode == "drop_outbox_on_error") {
            // Deliberate demo bug: deletes queued sync work on transient failure while UI still looks saved.
            db.outboxDao().deleteById(outboxId)
            return
        }
        db.noteDao().updateSyncStatus(clientId, SyncStatus.PENDING)
        db.outboxDao().recordAttemptFailure(outboxId, error)
    }
}
