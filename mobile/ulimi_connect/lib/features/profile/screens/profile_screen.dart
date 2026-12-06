import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({
    super.key,
    required this.farmerId,
    required this.name,
    required this.reference,
    required this.camp,
    required this.district,
    required this.nrc,
    required this.primaryCrop,
    required this.cooperative,
    required this.mobileNumber,
    required this.farmSize,
    required this.language,
    required this.isVerified,
    required this.baseUrl,
    required this.accessToken,
  });

  final String farmerId;
  final String name;
  final String reference;
  final String camp;
  final String district;
  final String nrc;
  final String primaryCrop;
  final String cooperative;
  final String mobileNumber;
  final String farmSize;
  final String language;
  final bool isVerified;
  final String baseUrl;
  final String accessToken;

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  late final Future<Uint8List> _qrCodeFuture = _fetchQrCode();
  Uint8List? _qrCodeBytes;
  bool _isSaving = false;

  Uri _qrCodeUri() =>
      Uri.parse('${widget.baseUrl}/farmers/${widget.farmerId}/qr-code/');

  Map<String, String> get _headers {
    final headers = <String, String>{};
    if (widget.accessToken.trim().isNotEmpty) {
      headers['Authorization'] = 'Bearer ${widget.accessToken.trim()}';
    }
    return headers;
  }

  Future<Uint8List> _fetchQrCode() async {
    if (widget.accessToken.trim().isEmpty) {
      throw Exception('Sign in is required to load your live QR card.');
    }
    final response = await http.get(_qrCodeUri(), headers: _headers);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw Exception('Unable to load QR code (${response.statusCode})');
    }
    _qrCodeBytes = response.bodyBytes;
    return response.bodyBytes;
  }

  Future<void> _downloadQr() async {
    if (_isSaving) {
      return;
    }

    if (widget.accessToken.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Sign in to download your QR card.')),
      );
      return;
    }

    setState(() => _isSaving = true);
    try {
      if (Platform.isAndroid) {
        final storage = await Permission.storage.request();
        if (storage.isDenied) {
          final extStorage = await Permission.manageExternalStorage.request();
          if (extStorage.isDenied) {
             throw Exception('Storage permission denied. Please enable it in app settings.');
          }
        }
      }

      final bytes = _qrCodeBytes ?? await _fetchQrCode();

      final targetDir = await _resolveDownloadDirectory();
      if (!targetDir.existsSync()) {
        await targetDir.create(recursive: true);
      }

      final file = File('${targetDir.path}/ulimi_connect_qr_${widget.reference}.png');
      await file.writeAsBytes(bytes, flush: true);

      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            Platform.isAndroid
                ? 'QR card saved to Downloads.'
                : 'QR card saved to ${file.path}',
          ),
        ),
      );
    } on Exception catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not save QR card: $error')),
      );
    } finally {
      if (mounted) {
        setState(() => _isSaving = false);
      }
    }
  }

  Future<Directory> _resolveDownloadDirectory() async {
    if (Platform.isAndroid) {
      return Directory('/storage/emulated/0/Download');
    }

    final downloadsDirectory = await getDownloadsDirectory();
    if (downloadsDirectory != null) {
      return downloadsDirectory;
    }

    final externalDirectory = await getExternalStorageDirectory();
    if (externalDirectory != null) {
      return externalDirectory;
    }

    return getApplicationDocumentsDirectory();
  }

  @override
  Widget build(BuildContext context) => ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 120),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'My profile',
                  style: Theme.of(context)
                      .textTheme
                      .titleMedium
                      ?.copyWith(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 18),
                _ProfileLabelValue(label: 'Full name', value: widget.name),
                _ProfileLabelValue(
                    label: 'Farmer reference', value: widget.reference,),
                _ProfileLabelValue(label: 'Camp', value: widget.camp),
                _ProfileLabelValue(label: 'District', value: widget.district),
                _ProfileLabelValue(label: 'NRC', value: widget.nrc),
                _ProfileLabelValue(
                    label: 'Primary crop', value: widget.primaryCrop,),
                _ProfileLabelValue(
                    label: 'Cooperative', value: widget.cooperative,),
                _ProfileLabelValue(
                    label: 'Mobile number', value: widget.mobileNumber,),
                _ProfileLabelValue(label: 'Farm size', value: widget.farmSize),
                _ProfileLabelValue(
                    label: 'Preferred language', value: widget.language,),
                _ProfileLabelValue(
                  label: 'Verification status',
                  value:
                      widget.isVerified ? 'Verified' : 'Pending verification',
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Farmer QR card',
                        style: Theme.of(context)
                            .textTheme
                            .titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 12, vertical: 8,),
                      decoration: BoxDecoration(
                        color: widget.isVerified
                            ? const Color(0xFFEAF6E8)
                            : const Color(0xFFFFF4DB),
                        borderRadius: BorderRadius.circular(999),
                      ),
                      child: Text(
                        widget.isVerified ? 'Verified' : 'Pending review',
                        style: TextStyle(
                          color: widget.isVerified
                              ? const Color(0xFF2F7D32)
                              : const Color(0xFFF9A825),
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                FutureBuilder<Uint8List>(
                  future: _qrCodeFuture,
                  builder: (context, snapshot) {
                    if (snapshot.connectionState == ConnectionState.waiting) {
                      return const SizedBox(
                        height: 220,
                        child: Center(child: CircularProgressIndicator()),
                      );
                    }
                    if (snapshot.hasError) {
                      final errorText = widget.accessToken.trim().isEmpty
                          ? 'Sign in to load your live QR card.'
                          : 'Unable to load QR card';
                      return Container(
                        height: 220,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(24),
                          color: const Color(0xFFF5F7F2),
                        ),
                        child: Text(
                          errorText,
                          style: Theme.of(context).textTheme.bodyLarge,
                          textAlign: TextAlign.center,
                        ),
                      );
                    }

                    final bytes = snapshot.data!;
                    return Column(
                      children: [
                        Container(
                          width: 200,
                          height: 200,
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(24),
                            border: Border.all(color: const Color(0xFFD9E3D1)),
                            color: Colors.white,
                          ),
                          child: Image.memory(bytes, fit: BoxFit.contain),
                        ),
                        const SizedBox(height: 12),
                        Text(
                          'Present this QR card to confirm your identity.',
                          textAlign: TextAlign.center,
                          style: Theme.of(context).textTheme.bodyMedium,
                        ),
                      ],
                    );
                  },
                ),
                const SizedBox(height: 18),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: _isSaving ? null : _downloadQr,
                    icon: _isSaving
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2.2),
                          )
                        : const Icon(Icons.download_rounded),
                    label: Text(_isSaving ? 'Saving…' : 'Download QR'),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
}

class _ProfileLabelValue extends StatelessWidget {
  const _ProfileLabelValue({
    required this.label,
    required this.value,
  });

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: const Color(0xFF617168),
                  fontWeight: FontWeight.w700,
                ),
          ),
          const SizedBox(height: 4),
          Text(
            value,
            style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
          ),
        ],
      ),
    );
}
