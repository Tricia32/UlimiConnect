import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../../../core/pdf_service.dart';
import '../../../core/theme.dart';
import '../../../core/tts_service.dart';

class FarmerIdScreen extends StatefulWidget {
  const FarmerIdScreen({
    super.key,
    required this.name,
    required this.nrc,
    required this.camp,
    required this.district,
    required this.isVerified,
    required this.reference,
    required this.farmerUuid,
    required this.baseUrl,
    required this.accessToken,
  });

  final String name;
  final String nrc;
  final String camp;
  final String district;
  final bool isVerified;
  final String reference;
  final String farmerUuid;
  final String baseUrl;
  final String accessToken;

  @override
  State<FarmerIdScreen> createState() => _FarmerIdScreenState();
}

class _FarmerIdScreenState extends State<FarmerIdScreen> {
  final GlobalKey _cardKey = GlobalKey();
  bool _isDownloading = false;
  Uint8List? _qrBytes;
  bool _qrLoading = true;
  String? _qrError;

  Uri get _qrUri => Uri.parse(
      '${widget.baseUrl}/farmers/${widget.farmerUuid}/qr-code/');

  Map<String, String> get _headers {
    final h = <String, String>{};
    final token = widget.accessToken.trim();
    if (token.isNotEmpty) h['Authorization'] = 'Bearer $token';
    return h;
  }

  @override
  void initState() {
    super.initState();
    _fetchQrCode();
  }

  Future<void> _fetchQrCode() async {
    if (widget.accessToken.trim().isEmpty) {
      setState(() {
        _qrLoading = false;
        _qrError = 'Sign in to load your QR code.';
      });
      return;
    }
    try {
      final response = await http.get(_qrUri, headers: _headers);
      if (response.statusCode >= 200 && response.statusCode < 300) {
        _qrBytes = response.bodyBytes;
      } else {
        _qrError = 'Unable to load QR code (${response.statusCode})';
      }
    } on Exception catch (_) {
      _qrError = 'Unable to load QR code';
    }
    if (mounted) setState(() => _qrLoading = false);
  }

  Future<void> _downloadPdf() async {
    setState(() => _isDownloading = true);
    try {
      final pdfBytes = await PdfService.generateIdCardPdf(
        name: widget.name,
        nrc: widget.nrc,
        camp: widget.camp,
        district: widget.district,
        isVerified: widget.isVerified,
        reference: widget.reference,
        qrBytes: _qrBytes,
      );

      await PdfService.sharePdf(
        pdfBytes,
        'ulimi_connect_id_${widget.reference.replaceAll(RegExp('[^a-zA-Z0-9]'), '_')}.pdf',
      );

      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('PDF ready to share or save')),
        );
      }
    } on Exception catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Failed to generate PDF: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _isDownloading = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: agroAppBar(
          context,
          'My Ulimi Connect ID',
          actions: [
            IconButton(
              onPressed: _isDownloading ? null : _downloadPdf,
              icon: _isDownloading
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.download_rounded),
            ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const Text(
              'Show this QR code to confirm your\nidentity as a verified Ulimi Connect farmer',
              style: TextStyle(
                fontSize: 14,
                color: AgroColors.textSecondary,
                height: 1.5,
              ),
            ),
            const SizedBox(height: 20),

            RepaintBoundary(
              key: _cardKey,
              child: Card(
                elevation: 0,
                color: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(24),
                  side: const BorderSide(color: AgroColors.cardBorder),
                ),
                child: Padding(
                  padding: const EdgeInsets.all(20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              'ULIMI CONNECT FARMER IDENTITY CARD',
                              style: Theme.of(context)
                                  .textTheme
                                  .titleMedium
                                  ?.copyWith(
                                    fontWeight: FontWeight.w800,
                                    letterSpacing: 0.2,
                                  ),
                            ),
                          ),
                          Container(
                            padding: const EdgeInsets.symmetric(
                                horizontal: 12, vertical: 8),
                            decoration: BoxDecoration(
                              color: widget.isVerified
                                  ? const Color(0xFFEAF6E8)
                                  : const Color(0xFFFFF4DB),
                              borderRadius: BorderRadius.circular(999),
                            ),
                            child: Text(
                              widget.isVerified
                                  ? 'Verified'
                                  : 'Pending review',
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
                      const SizedBox(height: 16),
                      Center(
                        child: Container(
                          width: 200,
                          height: 200,
                          padding: const EdgeInsets.all(8),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(24),
                            color: Colors.white,
                          ),
                          child: _buildQrCode(),
                        ),
                      ),
                      const SizedBox(height: 16),
                      Text(
                        widget.name,
                        style: const TextStyle(
                          fontSize: 18,
                          fontWeight: FontWeight.w800,
                          color: AgroColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        widget.nrc,
                        style: const TextStyle(
                          fontSize: 13,
                          color: AgroColors.textSecondary,
                          fontFamily: 'monospace',
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        '${widget.camp} Camp',
                        style: const TextStyle(
                          fontSize: 13,
                          color: AgroColors.textSecondary,
                        ),
                      ),
                      Text(
                        widget.district,
                        style: const TextStyle(
                          fontSize: 13,
                          color: AgroColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 8,
                        runSpacing: 4,
                        children: [
                          Text(
                            'Farmer ID: ${widget.reference}',
                            style: const TextStyle(
                              fontSize: 11,
                              color: AgroColors.textSecondary,
                              fontFamily: 'monospace',
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),

            const SizedBox(height: 24),

            Row(
              children: [
                Expanded(
                  child: FilledButton(
                    onPressed: _qrBytes != null ? _downloadPdf : null,
                    child: Text(_qrBytes != null
                        ? 'Download PDF'
                        : 'Loading QR...'),
                  ),
                ),
              ],
            ),

            const SizedBox(height: 16),

            Center(
              child: HearThisButton(
                label: 'Hear your ID details read aloud',
                onTap: () => speakFarmerIdDetails(
                  name: widget.name,
                  nrc: widget.nrc,
                  camp: widget.camp,
                  district: widget.district,
                  isVerified: widget.isVerified,
                ),
              ),
            ),
          ],
        ),
      );

  Widget _buildQrCode() {
    if (_qrLoading) {
      return const Center(
        child: CircularProgressIndicator(strokeWidth: 2),
      );
    }
    if (_qrError != null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.qr_code_2_rounded,
                size: 80, color: AgroColors.textSecondary),
            const SizedBox(height: 8),
            Text(_qrError!,
                textAlign: TextAlign.center,
                style: const TextStyle(
                    fontSize: 11, color: AgroColors.textSecondary)),
          ],
        ),
      );
    }
    return Image.memory(_qrBytes!, fit: BoxFit.contain);
  }
}
