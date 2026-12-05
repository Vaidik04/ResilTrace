package com.resiltrace.offlinenotes

import android.app.Application
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.resiltrace.offlinenotes.data.NoteEntity
import com.resiltrace.offlinenotes.data.NotesRepository
import kotlinx.coroutines.launch

class OfflineNotesApp : Application()

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val repository = NotesRepository(applicationContext)
        setContent {
            MaterialTheme {
                OfflineNotesScreen(repository)
            }
        }
    }
}

@Composable
private fun OfflineNotesScreen(repository: NotesRepository) {
    val notes by repository.observeNotes().collectAsState(initial = emptyList())
    val scope = rememberCoroutineScope()
    var title by remember { mutableStateOf("") }
    var body by remember { mutableStateOf("") }
    var statusBanner by remember { mutableStateOf("Ready") }

    Scaffold { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(16.dp),
        ) {
            Text("ResilTrace Offline Notes", style = MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.height(4.dp))
            Text(statusBanner, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(12.dp))

            OutlinedTextField(
                value = title,
                onValueChange = { title = it },
                label = { Text("Note Title") },
                modifier = Modifier
                    .fillMaxWidth()
                    .semantics { contentDescription = "note_title_input" },
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = body,
                onValueChange = { body = it },
                label = { Text("Note Body") },
                modifier = Modifier
                    .fillMaxWidth()
                    .semantics { contentDescription = "note_body_input" },
            )
            Spacer(Modifier.height(10.dp))

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = {
                        if (title.isNotBlank()) {
                            val t = title.trim()
                            val b = body.trim()
                            scope.launch {
                                repository.saveNoteLocallyAndQueueSync(title = t, body = b)
                                title = ""
                                body = ""
                                statusBanner = "Saved locally"
                            }
                        }
                    },
                ) {
                    Text("Save Note")
                }
                Button(onClick = { repository.enqueueSyncWork() }) {
                    Text("Sync Now")
                }
            }

            Spacer(Modifier.height(16.dp))
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(notes, key = { it.clientId }) { note ->
                    NoteRow(note)
                }
            }
        }
    }
}

@Composable
private fun NoteRow(note: NoteEntity) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(note.title, style = MaterialTheme.typography.titleMedium)
            if (note.body.isNotBlank()) {
                Text(note.body, style = MaterialTheme.typography.bodyMedium)
            }
            Spacer(Modifier.height(4.dp))
            Text(
                text = "Status: ${note.syncStatus} (${note.clientId})",
                style = MaterialTheme.typography.labelSmall,
            )
        }
    }
}
