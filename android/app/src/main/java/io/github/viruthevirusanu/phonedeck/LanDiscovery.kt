package io.github.viruthevirusanu.phonedeck

import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException

internal data class DiscoveredLaptop(val name: String, val address: String, val port: Int) {
    val hostKey: String
        get() = if (address.contains(':')) "[$address]:$port" else "$address:$port"

    val origin: String
        get() = "http://$hostKey"

    val displayLabel: String
        get() = "$name\n$hostKey"
}

/**
 * Sends the PhoneDeck discovery probe to the local broadcast addresses and collects
 * replies.  The response contains only a display name and port; pairing still requires
 * an explicit tap and the normal pairing screen.
 */
internal class LanDiscovery {
    companion object {
        const val PORT = 8766
        const val PROBE = "{\"phonedeck\":\"discover\",\"v\":1}"
        private const val MAX_RESULTS = 16
        private const val RECEIVE_BUFFER = 1024
    }

    fun discover(timeoutMs: Long = 1500): List<DiscoveredLaptop> {
        val results = LinkedHashMap<String, DiscoveredLaptop>()
        val targets = broadcastTargets()
        try {
            DatagramSocket().use { socket ->
                socket.broadcast = true
                socket.soTimeout = 150
                val probe = PROBE.toByteArray(Charsets.UTF_8)
                for (target in targets) {
                    try {
                        socket.send(DatagramPacket(probe, probe.size, InetAddress.getByName(target), PORT))
                    } catch (_: Exception) {
                        // One unreachable interface must not stop the others.
                    }
                }

                val deadline = System.currentTimeMillis() + timeoutMs
                val buffer = ByteArray(RECEIVE_BUFFER)
                while (System.currentTimeMillis() < deadline && results.size < MAX_RESULTS) {
                    val packet = DatagramPacket(buffer, buffer.size)
                    try {
                        socket.receive(packet)
                    } catch (_: SocketTimeoutException) {
                        continue
                    } catch (_: Exception) {
                        break
                    }
                    val laptop = parse(packet) ?: continue
                    val key = "${laptop.address}:${laptop.port}"
                    if (!results.containsKey(key)) results[key] = laptop
                }
            }
        } catch (_: Exception) {
            // Return anything collected before the socket failed.
        }
        return results.values.toList()
    }

    private fun broadcastTargets(): List<String> {
        val targets = linkedSetOf("255.255.255.255")
        try {
            val interfaces = NetworkInterface.getNetworkInterfaces() ?: return targets.toList()
            for (iface in interfaces) {
                if (!iface.isUp || iface.isLoopback) continue
                for (address in iface.interfaceAddresses) {
                    if (address.address !is Inet4Address) continue
                    address.broadcast?.hostAddress?.let { targets.add(it) }
                }
            }
        } catch (_: Exception) {
            // Keep the global broadcast address even if interface enumeration fails.
        }
        return targets.toList()
    }

    private fun parse(packet: DatagramPacket): DiscoveredLaptop? {
        return try {
            val text = String(packet.data, packet.offset, packet.length, Charsets.UTF_8)
            val body = JSONObject(text)
            val port = body.optInt("port", -1)
            val name = cleanName(body.optString("name", ""))
            val address = packet.address?.hostAddress
            if (body.optString("phonedeck") != "phone" ||
                body.optInt("v", -1) != 1 ||
                port !in 1..65535 ||
                address == null
            ) {
                null
            } else {
                DiscoveredLaptop(name, address, port)
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun cleanName(raw: String): String {
        val cleaned = raw
            .map { if (it.code in 32..126) it else ' ' }
            .joinToString("")
            .replace(Regex("\\s+"), " ")
            .trim()
            .take(64)
            .trim()
        return cleaned.ifEmpty { "PhoneDeck" }
    }
}
