package com.altoque.app

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UpdateCheckerTest {
    @Test
    fun detectsNewerReleaseTags() {
        assertTrue(UpdateChecker.isNewer("v1.2.0", "1.1.0"))
        assertTrue(UpdateChecker.isNewer("v1.10.0", "1.9.9"))
        assertTrue(UpdateChecker.isNewer("v2.0.0", "1.9.9-dev.12"))
        assertFalse(UpdateChecker.isNewer("v1.1.0", "1.1.0"))
        assertFalse(UpdateChecker.isNewer("v1.1.0", "1.1.0-dev.8"))
        assertFalse(UpdateChecker.isNewer("v1.0.9", "1.1.0"))
        assertFalse(UpdateChecker.isNewer("sin-version", "1.1.0"))
    }
}
