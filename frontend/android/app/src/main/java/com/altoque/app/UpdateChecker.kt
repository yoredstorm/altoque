package com.altoque.app

object UpdateChecker {
    fun isNewer(latestTag: String, currentVersion: String): Boolean {
        val latest = parse(latestTag) ?: return false
        val current = parse(currentVersion) ?: return false
        for (index in 0 until 3) {
            if (latest[index] != current[index]) {
                return latest[index] > current[index]
            }
        }
        return false
    }

    private fun parse(value: String): IntArray? {
        val clean = value.trim()
            .removePrefix("v")
            .removePrefix("V")
            .substringBefore('-')
            .substringBefore('+')
        if (clean.isEmpty()) return null
        val parts = clean.split('.').mapNotNull { it.toIntOrNull() }
        if (parts.isEmpty()) return null
        return intArrayOf(
            parts.getOrElse(0) { 0 },
            parts.getOrElse(1) { 0 },
            parts.getOrElse(2) { 0 },
        )
    }
}
