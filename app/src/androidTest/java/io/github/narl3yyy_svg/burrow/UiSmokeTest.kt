package io.github.narl3yyy_svg.burrow

import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** The screens: add a tunnel, see a config error, open, delete. No network needed. */
@RunWith(AndroidJUnit4::class)
class UiSmokeTest {
    @get:Rule
    val rule = createAndroidComposeRule<MainActivity>()

    @Before
    fun clean() = removeTunnels("ui")

    @After
    fun cleanAfter() = removeTunnels("ui")

    @Test
    fun addEditAndDeleteATunnel() {
        rule.onNodeWithTag("addButton").performClick()
        rule.onNodeWithTag("createEmpty").performClick()
        rule.onNodeWithTag("nameField").performTextReplacement("ui-test")

        // A broken key is reported with its line and blocks saving.
        rule.onNodeWithTag("configField").performTextReplacement("[Interface]\nPrivateKey = nope\n")
        rule.onNodeWithText("Error: Line 2: PrivateKey is not a valid WireGuard key.").assertExists()
        rule.onNodeWithTag("saveButton").assertIsNotEnabled()

        rule.onNodeWithTag("configField").performTextReplacement(ConfigCheck.template() + "Address = 10.7.0.2/32\n")
        rule.onNodeWithTag("saveButton").performClick()
        rule.waitUntil(10_000) { tunnels.store.exists("ui-test") }
        rule.onNodeWithText("Public key").assertExists()

        rule.onNodeWithTag("deleteButton").performClick()
        rule.onNodeWithTag("confirmDelete").performClick()
        rule.waitUntil(10_000) { !tunnels.store.exists("ui-test") }
        assertTrue(tunnels.store.names().none { it.startsWith("ui") })
    }
}
