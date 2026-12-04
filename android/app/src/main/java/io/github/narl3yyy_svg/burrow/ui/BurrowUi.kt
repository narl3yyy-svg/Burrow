package io.github.narl3yyy_svg.burrow.ui

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.net.Uri
import android.net.VpnService
import android.os.SystemClock
import android.provider.OpenableColumns
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import io.github.narl3yyy_svg.burrow.BuildConfig
import io.github.narl3yyy_svg.burrow.ConfigCheck
import io.github.narl3yyy_svg.burrow.MainViewModel
import io.github.narl3yyy_svg.burrow.Screen
import io.github.narl3yyy_svg.burrow.Status
import io.github.narl3yyy_svg.burrow.TunnelItem
import io.github.narl3yyy_svg.burrow.TunnelManager
import io.github.narl3yyy_svg.burrow.TunnelStats
import io.github.narl3yyy_svg.burrow.TunnelStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val Blue = Color(0xFF2F80ED)
private val Green = Color(0xFF27AE60)

@Composable
fun BurrowUi(openTunnel: String?) {
    val context = LocalContext.current
    val dark = isSystemInDarkTheme()
    val colors = when {
        android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.S -> if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        dark -> darkColorScheme(primary = Blue)
        else -> lightColorScheme(primary = Blue)
    }
    MaterialTheme(colorScheme = colors) {
        val vm: MainViewModel = viewModel()
        LaunchedEffect(openTunnel) {
            if (openTunnel != null) vm.screen = Screen.Detail(openTunnel)
        }
        val snackbar = remember { SnackbarHostState() }
        LaunchedEffect(vm.tunnels) {
            vm.tunnels.errors.collect { snackbar.showSnackbar(it) }
        }
        val items by vm.tunnels.items.collectAsStateWithLifecycle()

        // Android asks once for permission to set up a VPN; the switch that
        // asked is turned on when it is granted.
        var wanted by remember { mutableStateOf<String?>(null) }
        val vpnPermission = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
            val name = wanted
            wanted = null
            if (r.resultCode == Activity.RESULT_OK && name != null) vm.tunnels.setUp(name, true)
        }
        val toggle: (String, Boolean) -> Unit = { name, on ->
            val ask = if (on) VpnService.prepare(context) else null
            if (ask != null) {
                wanted = name
                vpnPermission.launch(ask)
            } else {
                vm.tunnels.setUp(name, on)
            }
        }

        when (val s = vm.screen) {
            Screen.List -> TunnelList(vm, items, snackbar, toggle)
            is Screen.Detail -> {
                BackHandler { vm.screen = Screen.List }
                val item = items.firstOrNull { it.name == s.name }
                if (item == null) {
                    LaunchedEffect(items) { if (items.isNotEmpty() || !vm.tunnels.store.exists(s.name)) vm.screen = Screen.List }
                } else {
                    TunnelDetail(vm, item, snackbar, toggle)
                }
            }
            is Screen.Edit -> {
                BackHandler { vm.saveError = null; vm.screen = s.backTo }
                Editor(vm, s)
            }
        }
    }
}

private fun statusText(s: Status) = when (s) {
    Status.UP -> "Connected"
    Status.CONNECTING -> "Connecting…"
    Status.DISCONNECTING -> "Disconnecting…"
    Status.DOWN -> "Off"
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TunnelList(
    vm: MainViewModel,
    items: List<TunnelItem>,
    snackbar: SnackbarHostState,
    toggle: (String, Boolean) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var addMenu by remember { mutableStateOf(false) }
    var overflow by remember { mutableStateOf(false) }
    var about by remember { mutableStateOf(false) }
    var restoreOnBoot by remember { mutableStateOf(vm.tunnels.prefs.restoreOnBoot) }

    val importFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) scope.launch {
            val imported = withContext(Dispatchers.IO) { readImport(context, uri) }
            if (imported == null) snackbar.showSnackbar("That file could not be read as a WireGuard config.")
            else vm.screen = Screen.Edit(null, uniqueName(imported.first, items), imported.second, Screen.List)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Burrow") },
                actions = {
                    IconButton(onClick = { overflow = true }) { Icon(Icons.Filled.MoreVert, "More") }
                    DropdownMenu(expanded = overflow, onDismissRequest = { overflow = false }) {
                        DropdownMenuItem(
                            text = { Text("Reconnect after restart") },
                            leadingIcon = { Checkbox(checked = restoreOnBoot, onCheckedChange = null) },
                            onClick = {
                                restoreOnBoot = !restoreOnBoot
                                vm.tunnels.prefs.restoreOnBoot = restoreOnBoot
                            },
                        )
                        DropdownMenuItem(text = { Text("About Burrow") }, onClick = { overflow = false; about = true })
                    }
                },
            )
        },
        floatingActionButton = {
            Box {
                FloatingActionButton(onClick = { addMenu = true }, modifier = Modifier.testTag("addButton")) {
                    Icon(Icons.Filled.Add, "Add tunnel")
                }
                DropdownMenu(expanded = addMenu, onDismissRequest = { addMenu = false }) {
                    DropdownMenuItem(
                        text = { Text("Add empty tunnel") },
                        modifier = Modifier.testTag("createEmpty"),
                        onClick = {
                            addMenu = false
                            vm.screen = Screen.Edit(null, uniqueName("wg0", items), ConfigCheck.template(), Screen.List)
                        },
                    )
                    DropdownMenuItem(
                        text = { Text("Import from file…") },
                        onClick = { addMenu = false; importFile.launch(arrayOf("*/*")) },
                    )
                }
            }
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { pad ->
        if (items.isEmpty()) {
            Column(
                Modifier.fillMaxSize().padding(pad).padding(32.dp),
                verticalArrangement = Arrangement.Center,
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text("No tunnels yet", style = MaterialTheme.typography.titleLarge)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Tap + to add an empty tunnel or import a .conf file from your VPN provider.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        } else {
            LazyColumn(Modifier.fillMaxSize().padding(pad)) {
                items(items, key = { it.name }) { t ->
                    ListItem(
                        modifier = Modifier.testTag("tunnel:${t.name}").clickable { vm.screen = Screen.Detail(t.name) },
                        headlineContent = { Text(t.name) },
                        supportingContent = {
                            Text(statusText(t.status), color = if (t.status == Status.UP) Green else Color.Unspecified)
                        },
                        trailingContent = {
                            Switch(
                                checked = t.status == Status.UP || t.status == Status.CONNECTING,
                                enabled = t.status == Status.UP || t.status == Status.DOWN,
                                onCheckedChange = { toggle(t.name, it) },
                                modifier = Modifier.testTag("switch:${t.name}"),
                            )
                        },
                    )
                    HorizontalDivider()
                }
            }
        }
    }
    if (about) {
        AlertDialog(
            onDismissRequest = { about = false },
            confirmButton = { TextButton(onClick = { about = false }) { Text("OK") } },
            title = { Text("Burrow ${BuildConfig.VERSION_NAME}") },
            text = {
                Text(
                    "WireGuard tunnels: add a tunnel, switch it on, you're connected.\n\n" +
                        "Built on the official WireGuard library. GPL-3.0-or-later.\n" +
                        "github.com/narl3yyy-svg/Burrow",
                )
            },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TunnelDetail(
    vm: MainViewModel,
    item: TunnelItem,
    snackbar: SnackbarHostState,
    toggle: (String, Boolean) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var confirmDelete by remember { mutableStateOf(false) }
    var text by remember(item.name) { mutableStateOf<String?>(null) }
    LaunchedEffect(item.name) { text = vm.tunnels.read(item.name) }
    val parsed = remember(text) { text?.let(ConfigCheck::parse) }
    val export = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val body = text
        if (uri != null && body != null) scope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching { context.contentResolver.openOutputStream(uri, "wt")!!.use { it.write(body.toByteArray()) } }.isSuccess
            }
            snackbar.showSnackbar(if (ok) "Exported ${item.name}.conf" else "Could not export ${item.name}")
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(item.name) },
                navigationIcon = {
                    IconButton(onClick = { vm.screen = Screen.List }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back")
                    }
                },
                actions = {
                    IconButton(onClick = { vm.edit(item.name) }, modifier = Modifier.testTag("editButton")) {
                        Icon(Icons.Filled.Edit, "Edit")
                    }
                    IconButton(onClick = { export.launch("${item.name}.conf") }) { Icon(Icons.Filled.Share, "Export") }
                    IconButton(onClick = { confirmDelete = true }, modifier = Modifier.testTag("deleteButton")) {
                        Icon(Icons.Filled.Delete, "Delete")
                    }
                },
            )
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { pad ->
        Column(
            Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    statusText(item.status),
                    style = MaterialTheme.typography.titleLarge,
                    color = if (item.status == Status.UP) Green else Color.Unspecified,
                    modifier = Modifier.weight(1f),
                )
                Switch(
                    checked = item.status == Status.UP || item.status == Status.CONNECTING,
                    enabled = item.status == Status.UP || item.status == Status.DOWN,
                    onCheckedChange = { toggle(item.name, it) },
                    modifier = Modifier.testTag("detailSwitch"),
                )
            }
            if (item.status == Status.UP) LiveStats(vm.tunnels, item.name)

            parsed?.let { cfg ->
                Section("Interface") {
                    Field("Public key", cfg.publicKey, copy = true)
                    if (cfg.addresses.isNotEmpty()) Field("Addresses", cfg.addresses.joinToString(", "))
                    if (cfg.dns.isNotEmpty()) Field("DNS", cfg.dns.joinToString(", "))
                    cfg.mtu?.let { Field("MTU", it.toString()) }
                    if (cfg.fullTunnel) {
                        Text(
                            "All of your traffic goes through this tunnel while it is on.",
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
                cfg.peers.forEachIndexed { i, p ->
                    Section(if (cfg.peers.size > 1) "Peer ${i + 1}" else "Peer") {
                        Field("Public key", p.publicKey, copy = true)
                        if (p.endpoint.isNotEmpty()) Field("Endpoint", p.endpoint)
                        if (p.allowedIps.isNotEmpty()) Field("Allowed IPs", p.allowedIps.joinToString(", "))
                        if (p.persistentKeepalive > 0) Field("Keepalive", "every ${p.persistentKeepalive} s")
                    }
                }
            }
        }
    }
    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Delete ${item.name}?") },
            text = { Text("Its config and private key are removed from this device. This can't be undone.") },
            confirmButton = {
                TextButton(onClick = { confirmDelete = false; vm.delete(item.name) }, modifier = Modifier.testTag("confirmDelete")) {
                    Text("Delete")
                }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun LiveStats(tunnels: TunnelManager, name: String) {
    // Collected only while this screen is started: nothing polls in the background.
    val stats by remember(name) { tunnels.stats(name) }.collectAsStateWithLifecycle(initialValue = null)
    var previous by remember(name) { mutableStateOf<Pair<Long, TunnelStats>?>(null) }
    var rates by remember(name) { mutableStateOf(0L to 0L) }
    val s = stats ?: return
    LaunchedEffect(s) {
        val now = SystemClock.elapsedRealtime()
        previous?.let { (t, p) ->
            val dt = (now - t).coerceAtLeast(1)
            rates = ((s.rx - p.rx).coerceAtLeast(0) * 1000 / dt) to ((s.tx - p.tx).coerceAtLeast(0) * 1000 / dt)
        }
        previous = now to s
    }
    val upFor = (SystemClock.elapsedRealtime() - s.upSinceElapsed) / 1000
    Section("Status") {
        if (s.upSinceElapsed > 0) Field("Connected for", duration(upFor))
        Field("Received", "${bytes(s.rx)}  (${bytes(rates.first)}/s)")
        Field("Sent", "${bytes(s.tx)}  (${bytes(rates.second)}/s)")
        if (s.latestHandshakeMillis > 0) {
            val ago = ((System.currentTimeMillis() - s.latestHandshakeMillis) / 1000).coerceAtLeast(0)
            Field("Latest handshake", "${duration(ago)} ago")
            if (ago > 180) Warning("No handshake for ${duration(ago)}: the peer may be unreachable.")
        } else if (upFor >= 15) {
            Warning("The peer hasn't answered yet. Check the endpoint, keys and your connection.")
        }
    }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            content()
        }
    }
}

@Composable
private fun Field(label: String, value: String, copy: Boolean = false) {
    val context = LocalContext.current
    Column(
        if (copy) Modifier.fillMaxWidth().clickable {
            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText(label, value))
        } else Modifier.fillMaxWidth(),
    ) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyMedium, fontFamily = if (copy) FontFamily.Monospace else null)
    }
}

@Composable
private fun Warning(text: String) {
    Text(text, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Editor(vm: MainViewModel, s: Screen.Edit) {
    val parsed = remember(s.text) { ConfigCheck.parse(s.text) }
    val nameOk = ConfigCheck.validName(s.name)
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(if (s.original == null) "New tunnel" else "Edit ${s.original}") },
                navigationIcon = {
                    IconButton(onClick = { vm.saveError = null; vm.screen = s.backTo }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, "Cancel")
                    }
                },
                actions = {
                    TextButton(
                        onClick = { vm.save(s) },
                        enabled = nameOk && parsed.ok,
                        modifier = Modifier.testTag("saveButton"),
                    ) { Text("Save") }
                },
            )
        },
    ) { pad ->
        Column(
            Modifier.fillMaxSize().padding(pad).imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            OutlinedTextField(
                value = s.name,
                onValueChange = { vm.screen = s.copy(name = it.trim()); vm.saveError = null },
                label = { Text("Name") },
                singleLine = true,
                isError = !nameOk,
                supportingText = { Text("1–15 letters, digits or _ = + . -") },
                keyboardOptions = KeyboardOptions(autoCorrect = false, keyboardType = KeyboardType.Ascii),
                modifier = Modifier.fillMaxWidth().testTag("nameField"),
            )
            parsed.publicKey.takeIf { it.isNotEmpty() }?.let { Field("Public key", it, copy = true) }
            OutlinedTextField(
                value = s.text,
                onValueChange = { vm.screen = s.copy(text = it); vm.saveError = null },
                label = { Text("Config") },
                textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace),
                minLines = 10,
                keyboardOptions = KeyboardOptions(
                    autoCorrect = false,
                    capitalization = KeyboardCapitalization.None,
                    keyboardType = KeyboardType.Ascii,
                ),
                modifier = Modifier.fillMaxWidth().testTag("configField"),
            )
            vm.saveError?.let { Warning(it) }
            parsed.issues.forEach { issue ->
                Text(
                    (if (issue.warning) "Warning: " else "Error: ") + issue,
                    color = if (issue.warning) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}

private fun uniqueName(base: String, items: List<TunnelItem>): String {
    val taken = items.map { it.name }.toSet()
    if (base !in taken) return base
    for (i in 2..99) {
        val suffix = "-$i"
        val candidate = base.take(15 - suffix.length) + suffix
        if (candidate !in taken) return candidate
    }
    return base
}

/** (suggested name, text) of a picked file, or null if it isn't a config. */
private fun readImport(context: Context, uri: Uri): Pair<String, String>? = runCatching {
    val name = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
        if (c.moveToFirst()) c.getString(0) else null
    } ?: "tunnel"
    val bytes = context.contentResolver.openInputStream(uri)!!.use { it.readNBytesCompat(TunnelStore.MAX_CONFIG_BYTES + 1) }
    if (bytes.size > TunnelStore.MAX_CONFIG_BYTES) return null
    val text = bytes.toString(Charsets.UTF_8)
    if (!text.contains("[Interface]", ignoreCase = true)) return null
    ConfigCheck.nameFromFile(name) to text
}.getOrNull()

private fun java.io.InputStream.readNBytesCompat(max: Int): ByteArray {
    val out = java.io.ByteArrayOutputStream()
    val buf = ByteArray(8192)
    while (out.size() < max) {
        val n = read(buf, 0, minOf(buf.size, max - out.size()))
        if (n < 0) break
        out.write(buf, 0, n)
    }
    return out.toByteArray()
}

private fun bytes(n: Long): String = when {
    n < 1024 -> "$n B"
    n < 1024 * 1024 -> "%.1f KiB".format(n / 1024.0)
    n < 1024L * 1024 * 1024 -> "%.1f MiB".format(n / (1024.0 * 1024))
    else -> "%.2f GiB".format(n / (1024.0 * 1024 * 1024))
}

private fun duration(seconds: Long): String {
    val h = seconds / 3600
    val m = seconds % 3600 / 60
    val s = seconds % 60
    return when {
        h > 0 -> "${h} h ${m} min"
        m > 0 -> "${m} min ${s} s"
        else -> "$s s"
    }
}
