/// CropGuard camera screen — farmer self-scan.
///
/// Full-screen camera viewfinder with a circular "Scan" FAB at the bottom.
/// After capture, navigates to [DetectionResultScreen] with the inference
/// result.
///
/// Flow: Open camera → frame crop leaf → tap Scan → TFLite inference
///       → result card slides up.
library;
import 'dart:async';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../services/tflite_service.dart';
import 'detection_result_screen.dart';

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key});

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  final TFLiteService _tfliteService = TFLiteService();
  bool _isProcessing = false;
  CameraController? _cameraController;
  bool _flashOn = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _initCamera();
    _tfliteService.loadModel().catchError((error) {
      if (mounted) {
        setState(() => _error = 'Model load failed: $error');
      }
    });
  }

  Future<void> _initCamera() async {
    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) {
        setState(() => _error = 'No cameras found on this device.');
        return;
      }

      final backCamera = cameras.firstWhere(
        (camera) => camera.lensDirection == CameraLensDirection.back,
        orElse: () => cameras.first,
      );

      final controller = CameraController(
        backCamera,
        ResolutionPreset.high,
        enableAudio: false,
        imageFormatGroup: ImageFormatGroup.jpeg,
      );
      await controller.initialize();
      if (!mounted) {
        await controller.dispose();
        return;
      }
      setState(() {
        _cameraController = controller;
        _error = null;
      });
    } on CameraException catch (e) {
      setState(() => _error = 'Camera error: ${e.description ?? e.code}');
    } on Exception catch (e) {
      setState(() => _error = 'Could not initialise camera: $e');
    }
  }

  Future<void> _captureAndClassify() async {
    if (_isProcessing || _cameraController == null) return;
    setState(() => _isProcessing = true);

    try {
      final photo = await _cameraController!.takePicture();
      final imageFile = File(photo.path);
      final result = await _tfliteService.classify(imageFile);

      if (!mounted) return;
      unawaited(Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => DetectionResultScreen(
            result: result,
            imageFile: imageFile,
          ),
        ),
      ),);
    } on Exception catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Scan failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _isProcessing = false);
    }
  }

  Future<void> _pickFromGallery() async {
    if (_isProcessing) return;
    setState(() => _isProcessing = true);

    try {
      final picker = ImagePicker();
      final picked = await picker.pickImage(
        source: ImageSource.gallery,
        maxWidth: 1024,
        maxHeight: 1024,
      );
      if (picked == null) {
        if (mounted) {
          setState(() => _isProcessing = false);
        }
        return;
      }

      final imageFile = File(picked.path);
      final result = await _tfliteService.classify(imageFile);
      if (!mounted) return;
      unawaited(Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => DetectionResultScreen(
            result: result,
            imageFile: imageFile,
          ),
        ),
      ),);
    } on Exception catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Gallery scan failed: $e')),
        );
      }
    } finally {
      if (mounted) {
        setState(() => _isProcessing = false);
      }
    }
  }

  Future<void> _toggleFlash() async {
    if (_cameraController == null) return;
    _flashOn = !_flashOn;
    await _cameraController!.setFlashMode(
      _flashOn ? FlashMode.torch : FlashMode.off,
    );
    if (mounted) {
      setState(() {});
    }
  }

  @override
  void dispose() {
    _cameraController?.dispose();
    _tfliteService.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_error != null) {
      return Scaffold(
        appBar: AppBar(
          title: const Text('CropGuard — Scan Your Crop'),
          backgroundColor: Colors.green.shade800,
        ),
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.camera_alt_outlined, size: 64, color: Colors.grey),
                const SizedBox(height: 16),
                Text(_error!, textAlign: TextAlign.center),
                const SizedBox(height: 16),
                FilledButton(
                  onPressed: _initCamera,
                  child: const Text('Retry'),
                ),
              ],
            ),
          ),
        ),
      );
    }

    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: const Text('CropGuard — Scan Your Crop'),
        backgroundColor: Colors.green.shade800,
      ),
      body: Stack(
        alignment: Alignment.center,
        children: [
          if (_cameraController != null && _cameraController!.value.isInitialized)
            CameraPreview(_cameraController!)
          else
            const Center(child: CircularProgressIndicator(color: Colors.white)),

          Positioned(
            top: 24,
            left: 16,
            right: 16,
            child: SafeArea(
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                decoration: BoxDecoration(
                  color: Colors.black45,
                  borderRadius: BorderRadius.circular(18),
                ),
                child: const Text(
                  'Point camera at a maize leaf — fill the frame',
                  style: TextStyle(color: Colors.white, fontWeight: FontWeight.w600),
                  textAlign: TextAlign.center,
                ),
              ),
            ),
          ),

          Positioned(
            bottom: 30,
            left: 24,
            right: 24,
            child: SafeArea(
              top: false,
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                children: [
                  IconButton(
                    onPressed: _isProcessing ? null : _pickFromGallery,
                    icon: const Icon(Icons.photo_library_rounded),
                    color: Colors.white,
                    iconSize: 30,
                  ),
                  FloatingActionButton.large(
                    onPressed: _isProcessing ? null : _captureAndClassify,
                    backgroundColor: Colors.green.shade700,
                    child: _isProcessing
                        ? const CircularProgressIndicator(color: Colors.white)
                        : const Icon(Icons.center_focus_strong, size: 36),
                  ),
                  IconButton(
                    onPressed: _toggleFlash,
                    icon: Icon(
                      _flashOn ? Icons.flash_on_rounded : Icons.flash_off_rounded,
                    ),
                    color: Colors.white,
                    iconSize: 30,
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
