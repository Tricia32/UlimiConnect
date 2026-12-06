import 'dart:io';
import 'dart:typed_data';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../../../../core/facial_biometric_service.dart';
import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

class Step6PhotoScreen extends StatefulWidget {
  const Step6PhotoScreen({super.key});

  @override
  State<Step6PhotoScreen> createState() => _Step6PhotoScreenState();
}

class _Step6PhotoScreenState extends State<Step6PhotoScreen> {
  CameraController? _cameraController;
  bool _isStarting = false;
  bool _isProcessing = false;
  String? _error;
  List<double> _embedding = const [];

  File? _nrcFrontFile;
  File? _nrcBackFile;
  String? _nrcFrontName;
  String? _nrcBackName;

  bool get _isVerified => _embedding.isNotEmpty;

  @override
  void initState() {
    super.initState();
    final draft = context.read<RegistrationNotifier>().draft;
    _embedding = draft.faceEmbedding;
    _nrcFrontFile = draft.nrcFrontPhotoFile;
    _nrcBackFile = draft.nrcBackPhotoFile;
    _nrcFrontName = draft.nrcFrontPhotoName;
    _nrcBackName = draft.nrcBackPhotoName;
  }

  @override
  void dispose() {
    _cameraController?.dispose();
    super.dispose();
  }

  Future<void> _startCamera() async {
    setState(() {
      _isStarting = true;
      _error = null;
    });

    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) {
        throw CameraException('no_camera', 'No cameras found on this device.');
      }

      final frontCamera = cameras.firstWhere(
        (camera) => camera.lensDirection == CameraLensDirection.front,
        orElse: () => cameras.first,
      );
      final controller = CameraController(
        frontCamera,
        ResolutionPreset.medium,
        enableAudio: false,
      );
      await controller.initialize();

      if (!mounted) {
        await controller.dispose();
        return;
      }

      await _cameraController?.dispose();
      setState(() {
        _cameraController = controller;
        _isStarting = false;
      });
    } on CameraException catch (error) {
      setState(() {
        _error = error.description ?? error.code;
        _isStarting = false;
      });
    } catch (error) {
      setState(() {
        _error = 'Could not open camera: $error';
        _isStarting = false;
      });
    }
  }

  Future<void> _captureFace() async {
    final controller = _cameraController;
    if (controller == null || !controller.value.isInitialized || _isProcessing) {
      return;
    }

    setState(() {
      _isProcessing = true;
      _error = null;
    });

    try {
      final photo = await controller.takePicture();
      final bytes = Uint8List.fromList(await photo.readAsBytes());
      final embedding = await FacialBiometricService()
          .extractEnrollmentEmbedding(bytes);

      if (embedding.length != 512) {
        throw FacialBiometricException(
          'Face template must be 512 dimensions.',
        );
      }

      if (!mounted) return;
      context.read<RegistrationNotifier>().updateFaceVerification(
            faceEmbedding: embedding,
          );
      await _cameraController?.dispose();
      setState(() {
        _cameraController = null;
        _embedding = embedding;
        _isProcessing = false;
      });
    } catch (error) {
      setState(() {
        _error = 'Face verification failed: $error';
        _isProcessing = false;
      });
    }
  }

  Future<void> _pickNrcPhoto({required bool isFront}) async {
    try {
      final picker = ImagePicker();
      final picked = await picker.pickImage(
        source: ImageSource.camera,
        imageQuality: 85,
      );
      if (picked == null) return;

      final file = File(picked.path);
      final name = isFront ? 'nrc-front.jpg' : 'nrc-back.jpg';
      setState(() {
        if (isFront) {
          _nrcFrontFile = file;
          _nrcFrontName = name;
        } else {
          _nrcBackFile = file;
          _nrcBackName = name;
        }
      });
      _saveNrcPhotos();
    } catch (e) {
      setState(() => _error = 'Could not capture NRC photo.');
    }
  }

  void _saveNrcPhotos() {
    context.read<RegistrationNotifier>().updateNrcPhotos(
          nrcFrontPhotoFile: _nrcFrontFile,
          nrcFrontPhotoName: _nrcFrontName,
          nrcBackPhotoFile: _nrcBackFile,
          nrcBackPhotoName: _nrcBackName,
        );
  }

  void _onNext() {
    if (!_isVerified) {
      setState(() {
        _error = 'Capture a live face check before continuing.';
      });
      return;
    }
    _saveNrcPhotos();
    context.read<RegistrationNotifier>().setStep(5);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: const Color(0xFFF8FAFC),
        body: SafeArea(
          child: Column(
            children: [
              Expanded(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      // Face capture
                      Container(
                        clipBehavior: Clip.antiAlias,
                        height: 280,
                        decoration: BoxDecoration(
                          color: AgroColors.primaryLight,
                          borderRadius: BorderRadius.circular(16),
                          border: Border.all(color: AgroColors.cardBorder),
                        ),
                        child: _cameraController != null &&
                                _cameraController!.value.isInitialized
                            ? CameraPreview(_cameraController!)
                            : Center(
                                child: _buildFaceStatus(),
                              ),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          Expanded(
                            child: _cameraController == null
                                ? FilledButton.icon(
                                    onPressed:
                                        _isStarting ? null : _startCamera,
                                    icon: _isStarting
                                        ? const SizedBox(
                                            width: 18,
                                            height: 18,
                                            child: CircularProgressIndicator(
                                                strokeWidth: 2,
                                                color: Colors.white,),
                                          )
                                        : const Icon(Icons.videocam_rounded),
                                    label: Text(_isStarting
                                        ? 'Opening...'
                                        : 'Open Camera',),
                                  )
                                : FilledButton.icon(
                                    onPressed:
                                        _isProcessing ? null : _captureFace,
                                    icon: _isProcessing
                                        ? const SizedBox(
                                            width: 18,
                                            height: 18,
                                            child: CircularProgressIndicator(
                                                strokeWidth: 2,
                                                color: Colors.white,),
                                          )
                                        : const Icon(Icons.check_rounded),
                                    label: Text(_isProcessing
                                        ? 'Processing...'
                                        : 'Capture Face',),
                                  ),
                          ),
                        ],
                      ),

                      const SizedBox(height: 24),
                      const Text(
                        'Identity Documents',
                        style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w800,
                          color: AgroColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 4),
                      const Text(
                        'Capture your NRC front and back for identity verification.',
                        style: TextStyle(
                          fontSize: 13,
                          color: AgroColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 12),

                      // NRC Front
                      _NrcCaptureCard(
                        label: 'NRC Front',
                        file: _nrcFrontFile,
                        onCapture: () => _pickNrcPhoto(isFront: true),
                      ),
                      const SizedBox(height: 12),

                      // NRC Back
                      _NrcCaptureCard(
                        label: 'NRC Back',
                        file: _nrcBackFile,
                        onCapture: () => _pickNrcPhoto(isFront: false),
                      ),

                      const SizedBox(height: 18),
                      Container(
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          color: Colors.white,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: AgroColors.cardBorder),
                        ),
                        child: const Text(
                          'Face verification uses a live camera. '
                          'NRC photos help verify your identity. '
                          'All data is transmitted securely.',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            fontSize: 13,
                            color: AgroColors.textSecondary,
                            height: 1.4,
                          ),
                        ),
                      ),

                      if (_error != null) ...[
                        const SizedBox(height: 14),
                        Text(
                          _error!,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: AgroColors.error,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
                child: SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _isVerified ? _onNext : null,
                    child: const Text('Next'),
                  ),
                ),
              ),
            ],
          ),
        ),
      );

  Widget _buildFaceStatus() => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            _isVerified ? Icons.verified_user_rounded : Icons.face_rounded,
            size: 48,
            color: AgroColors.primary,
          ),
          const SizedBox(height: 12),
          Text(
            _isVerified
                ? 'Live face template captured'
                : 'Open camera for live Face ID',
            textAlign: TextAlign.center,
            style: const TextStyle(
              color: AgroColors.textPrimary,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      );
}

class _NrcCaptureCard extends StatelessWidget {
  const _NrcCaptureCard({
    required this.label,
    required this.file,
    required this.onCapture,
  });
  final String label;
  final File? file;
  final VoidCallback onCapture;

  @override
  Widget build(BuildContext context) => InkWell(
        onTap: file != null ? null : onCapture,
        borderRadius: BorderRadius.circular(14),
        child: Container(
          height: 140,
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(
              color: file != null
                  ? AgroColors.success.withValues(alpha: 0.4)
                  : AgroColors.cardBorder,
              width: file != null ? 2 : 1,
            ),
          ),
          child: file != null
              ? Stack(
                  fit: StackFit.expand,
                  children: [
                    ClipRRect(
                      borderRadius: BorderRadius.circular(13),
                      child: Image.file(file!, fit: BoxFit.cover),
                    ),
                    Positioned(
                      top: 8,
                      right: 8,
                      child: Row(
                        children: [
                          Container(
                            padding: const EdgeInsets.symmetric(
                                horizontal: 8, vertical: 4,),
                            decoration: BoxDecoration(
                              color: AgroColors.success,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                const Icon(Icons.check_rounded,
                                    color: Colors.white, size: 14,),
                                const SizedBox(width: 4),
                                Text(label,
                                    style: const TextStyle(
                                        color: Colors.white,
                                        fontSize: 11,
                                        fontWeight: FontWeight.w700,),),
                              ],
                            ),
                          ),
                          const SizedBox(width: 6),
                          GestureDetector(
                            onTap: onCapture,
                            child: Container(
                              padding: const EdgeInsets.all(4),
                              decoration: BoxDecoration(
                                color: Colors.black45,
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: const Icon(Icons.refresh_rounded,
                                  color: Colors.white, size: 16,),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                )
              : Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.add_a_photo_rounded,
                          size: 32, color: AgroColors.textSecondary,),
                      const SizedBox(height: 6),
                      Text('Capture $label',
                          style: const TextStyle(
                              color: AgroColors.primary,
                              fontWeight: FontWeight.w600,
                              fontSize: 14,),),
                    ],
                  ),
                ),
        ),
      );
}
