package io.github.narl3yyy_svg.burrow

import android.app.Application
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.narl3yyy_svg.burrow.ui.BurrowUi
import kotlinx.coroutines.launch

sealed interface Screen {
    data object List : Screen
    data class Detail(val name: String) : Screen
    data class Edit(val original: String?, val name: String, val text: String, val backTo: Screen) : Screen
}

class MainViewModel(app: Application) : AndroidViewModel(app) {
    val tunnels = BurrowApp.get(app).tunnels
    var screen by mutableStateOf<Screen>(Screen.List)
    var saveError by mutableStateOf<String?>(null)

    fun edit(name: String) = viewModelScope.launch {
        val text = tunnels.read(name) ?: return@launch
        screen = Screen.Edit(name, name, text, Screen.Detail(name))
    }

    fun save(edit: Screen.Edit) = viewModelScope.launch {
        saveError = tunnels.save(edit.original, edit.name, edit.text)
        if (saveError == null) screen = Screen.Detail(edit.name)
    }

    fun delete(name: String) = viewModelScope.launch {
        tunnels.delete(name)
        screen = Screen.List
    }
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val start = intent?.getStringExtra(EXTRA_TUNNEL)
        setContent { BurrowUi(openTunnel = start) }
    }

    override fun onStart() {
        super.onStart()
        BurrowApp.get(this).tunnels.refresh()
    }

    companion object {
        /** Open this tunnel's details at start (used by the tests). */
        const val EXTRA_TUNNEL = "io.github.narl3yyy_svg.burrow.TUNNEL"
    }
}
