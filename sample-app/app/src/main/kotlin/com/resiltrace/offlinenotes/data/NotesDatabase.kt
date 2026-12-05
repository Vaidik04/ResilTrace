package com.resiltrace.offlinenotes.data

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

@Dao
interface NoteDao {
    @Query("SELECT * FROM notes ORDER BY updatedAtEpochMs DESC")
    fun observeNotes(): Flow<List<NoteEntity>>

    @Query("SELECT * FROM notes ORDER BY updatedAtEpochMs DESC")
    fun listAllSync(): List<NoteEntity>

    @Query("SELECT * FROM notes WHERE clientId = :clientId LIMIT 1")
    fun findByClientIdSync(clientId: String): NoteEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(note: NoteEntity)

    @Query("UPDATE notes SET syncStatus = :status WHERE clientId = :clientId")
    suspend fun updateSyncStatus(clientId: String, status: String)
}

@Dao
interface OutboxDao {
    @Query("SELECT * FROM sync_outbox WHERE status = 'PENDING' ORDER BY id ASC")
    suspend fun getPending(): List<OutboxEntry>

    @Query("SELECT * FROM sync_outbox ORDER BY id ASC")
    fun listAllSync(): List<OutboxEntry>

    @Query("SELECT COUNT(*) FROM sync_outbox WHERE status = 'PENDING'")
    fun countPendingSync(): Int

    @Query("SELECT COUNT(*) FROM sync_outbox WHERE status = 'FAILED'")
    fun countFailedSync(): Int

    @Insert
    suspend fun enqueue(entry: OutboxEntry): Long

    @Query("DELETE FROM sync_outbox WHERE id = :id")
    suspend fun deleteById(id: Long)

    @Query("UPDATE sync_outbox SET attemptCount = attemptCount + 1, lastError = :err WHERE id = :id")
    suspend fun recordAttemptFailure(id: Long, err: String)
}

@Database(entities = [NoteEntity::class, OutboxEntry::class], version = 1, exportSchema = false)
abstract class NotesDatabase : RoomDatabase() {
    abstract fun noteDao(): NoteDao
    abstract fun outboxDao(): OutboxDao

    companion object {
        @Volatile
        private var instance: NotesDatabase? = null

        fun getInstance(context: Context): NotesDatabase {
            return instance ?: synchronized(this) {
                instance ?: Room.databaseBuilder(
                    context.applicationContext,
                    NotesDatabase::class.java,
                    "resiltrace_offline_notes.db",
                ).build().also { instance = it }
            }
        }
    }
}
