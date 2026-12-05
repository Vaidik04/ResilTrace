package com.resiltrace.offlinenotes.data

import android.content.Context
import androidx.room.withTransaction
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import com.resiltrace.offlinenotes.sync.SyncNotesWorker
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * Debug-only toggle used to reproduce silent outbox-loss bugs in ResilTrace demos.
 * In normal operation (`bugMode = "none"`), failed syncs retain their outbox item and retry.
 */
object DebugBugToggle {
    @Volatile
    var bugMode: String = "none" // none | drop_outbox_on_error | duplicate_on_retry
}

class NotesRepository(
    private val context: Context,
    private val db: NotesDatabase = NotesDatabase.getInstance(context),
) {
    fun observeNotes() = db.noteDao().observeNotes()

    suspend fun saveNoteLocallyAndQueueSync(
        title: String,
        body: String,
        clientId: String = "note-${UUID.randomUUID().toString().take(8)}",
    ): NoteEntity {
        val note = NoteEntity(
            clientId = clientId,
            title = title,
            body = body,
            syncStatus = SyncStatus.PENDING,
        )
        db.withTransaction {
            db.noteDao().upsert(note)
            db.outboxDao().enqueue(OutboxEntry(noteClientId = clientId))
        }
        enqueueSyncWork()
        return note
    }

    fun enqueueSyncWork() {
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()
        val request = OneTimeWorkRequestBuilder<SyncNotesWorker>()
            .setConstraints(constraints)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 5, TimeUnit.SECONDS)
            .build()

        WorkManager.getInstance(context).enqueueUniqueWork(
            "resiltrace-notes-sync",
            ExistingWorkPolicy.REPLACE,
            request,
        )
    }
}
