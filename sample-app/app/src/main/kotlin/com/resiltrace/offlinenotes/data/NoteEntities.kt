package com.resiltrace.offlinenotes.data

import androidx.room.Entity
import androidx.room.PrimaryKey

object SyncStatus {
    const val PENDING = "PENDING"
    const val SYNCED = "SYNCED"
    const val FAILED = "FAILED"
}

@Entity(tableName = "notes")
data class NoteEntity(
    @PrimaryKey val clientId: String,
    val title: String,
    val body: String,
    val version: Int = 1,
    val syncStatus: String = SyncStatus.PENDING,
    val updatedAtEpochMs: Long = System.currentTimeMillis(),
)

@Entity(tableName = "sync_outbox")
data class OutboxEntry(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val noteClientId: String,
    val operation: String = "UPSERT",
    val attemptCount: Int = 0,
    val status: String = SyncStatus.PENDING,
    val lastError: String? = null,
    val createdAtEpochMs: Long = System.currentTimeMillis(),
)
