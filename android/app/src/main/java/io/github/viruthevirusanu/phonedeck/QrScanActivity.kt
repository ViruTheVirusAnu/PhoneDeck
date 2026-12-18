package io.github.viruthevirusanu.phonedeck

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.SystemClock
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * On-device QR scanner for the one-time pairing payload.
 *
 * The camera stream is decoded locally with ZXing core; no image is stored or sent anywhere.
 * A valid result is returned to MainActivity as [EXTRA_PAYLOAD] for strict parsing and a
 * confirmation dialog before any connection is attempted.
 */
class QrScanActivity : AppCompatActivity() {
    companion object {
        const val EXTRA_PAYLOAD = "payload"
        private const val DECODE_INTERVAL_MS = 200L
    }

    private lateinit var previewView: PreviewView
    private lateinit var status: TextView
    private var cameraProvider: ProcessCameraProvider? = null
    private var analysisExecutor: ExecutorService? = null
    private var imageAnalysis: ImageAnalysis? = null

    @Volatile
    private var handled = false

    private var lastAttempt = 0L

    private val permissionLauncher =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) {
                startCamera()
            } else {
                status.setText(R.string.scan_permission_denied)
                setResult(RESULT_CANCELED)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_qr_scan)
        previewView = findViewById(R.id.preview)
        status = findViewById(R.id.scan_status)
        status.setText(R.string.scan_instruction)
        val cancel = findViewById<Button>(R.id.scan_cancel)
        cancel.setOnClickListener { finish() }

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA)
            == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                val provider = future.get()
                cameraProvider = provider

                val preview = Preview.Builder().build().also {
                    it.setSurfaceProvider(previewView.surfaceProvider)
                }
                val analysis = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                val executor = Executors.newSingleThreadExecutor()
                analysisExecutor = executor
                imageAnalysis = analysis
                analysis.setAnalyzer(executor) { proxy -> analyze(proxy) }

                provider.unbindAll()
                provider.bindToLifecycle(
                    this,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    analysis
                )
            } catch (_: Exception) {
                releaseCamera()
                setResult(RESULT_CANCELED)
                Toast.makeText(applicationContext, R.string.scan_camera_error, Toast.LENGTH_LONG).show()
                finish()
            }
        }, ContextCompat.getMainExecutor(this))
    }

    @ExperimentalGetImage
    private fun analyze(proxy: ImageProxy) {
        try {
            if (handled) return
            val now = SystemClock.elapsedRealtime()
            if (now - lastAttempt < DECODE_INTERVAL_MS) return
            lastAttempt = now

            val text = decode(proxy) ?: return
            handled = true
            runOnUiThread {
                if (!isFinishing && !isDestroyed) {
                    setResult(RESULT_OK, Intent().putExtra(EXTRA_PAYLOAD, text))
                    finish()
                }
            }
        } finally {
            proxy.close()
        }
    }

    @ExperimentalGetImage
    private fun decode(proxy: ImageProxy): String? {
        val mediaImage = proxy.image ?: return null
        val plane = mediaImage.planes[0]
        val buffer = plane.buffer
        val width = mediaImage.width
        val height = mediaImage.height
        val rowStride = plane.rowStride
        val pixelStride = plane.pixelStride

        val data = ByteArray(width * height)
        val row = ByteArray(rowStride)
        buffer.rewind()
        var offset = 0
        for (y in 0 until height) {
            val remaining = buffer.remaining()
            if (remaining <= 0) break
            val length = minOf(rowStride, remaining)
            buffer.get(row, 0, length)
            var source = 0
            for (x in 0 until width) {
                if (source < length) data[offset] = row[source]
                offset += 1
                source += pixelStride
            }
        }

        val source = PlanarYUVLuminanceSource(data, width, height, 0, 0, width, height, false)
        val bitmap = BinaryBitmap(HybridBinarizer(source))
        val reader = MultiFormatReader()
        val hints = mapOf<DecodeHintType, Any>(
            DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
            DecodeHintType.TRY_HARDER to true
        )
        return try {
            reader.setHints(hints)
            reader.decode(bitmap).text
        } catch (_: Exception) {
            null
        } finally {
            reader.reset()
        }
    }

    private fun releaseCamera() {
        imageAnalysis?.clearAnalyzer()
        imageAnalysis = null
        cameraProvider?.unbindAll()
        cameraProvider = null
        analysisExecutor?.shutdown()
        analysisExecutor = null
    }

    override fun onDestroy() {
        handled = true
        releaseCamera()
        super.onDestroy()
    }
}
