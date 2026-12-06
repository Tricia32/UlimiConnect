import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:geolocator/geolocator.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

const _crops = [
  'White Maize',
  'Soya Beans',
  'Paddy Rice',
  'Groundnuts',
  'Sorghum',
  'Millet',
  'Cassava',
  'Sunflower',
  'Tobacco',
  'Cotton',
];

class Step3FarmDetailsScreen extends StatefulWidget {
  const Step3FarmDetailsScreen({super.key});

  @override
  State<Step3FarmDetailsScreen> createState() => _Step3FarmDetailsScreenState();
}

class _Step3FarmDetailsScreenState extends State<Step3FarmDetailsScreen> {
  final _totalLandCtrl = TextEditingController();
  final _cultivatedCtrl = TextEditingController();

  String? _farmingType;
  String? _primaryCrop;
  final Set<String> _selectedSecondaryCrops = {};
  double? _latitude;
  double? _longitude;
  bool _isCapturingGps = false;
  String? _gpsError;
  bool _gpsCaptured = false;

  @override
  void initState() {
    super.initState();
    final draft = context.read<RegistrationNotifier>().draft;
    if (draft.farmingType != null) _farmingType = draft.farmingType;
    if (draft.totalLandHectares != null) {
      _totalLandCtrl.text = draft.totalLandHectares!;
    }
    if (draft.cultivatedHectares != null) {
      _cultivatedCtrl.text = draft.cultivatedHectares!;
    }
    if (draft.primaryCrop != null) _primaryCrop = draft.primaryCrop;
    if (draft.secondaryCrops.isNotEmpty) {
      _selectedSecondaryCrops.addAll(draft.secondaryCrops);
    }
    _latitude = draft.latitude;
    _longitude = draft.longitude;
    _gpsCaptured = _latitude != null;
  }

  @override
  void dispose() {
    _totalLandCtrl.dispose();
    _cultivatedCtrl.dispose();
    super.dispose();
  }

  bool get _isValid => _farmingType != null &&
        _totalLandCtrl.text.trim().isNotEmpty &&
        _cultivatedCtrl.text.trim().isNotEmpty &&
        _primaryCrop != null;

  String? _validateCultivated(String? value) {
    if (value == null || value.trim().isEmpty) return 'Required';
    final total = double.tryParse(_totalLandCtrl.text.trim());
    final cultivated = double.tryParse(value.trim());
    if (cultivated == null) return 'Enter a valid number';
    if (total != null && cultivated > total) {
      return 'Cannot exceed total land size';
    }
    return null;
  }

  Future<void> _captureGps() async {
    setState(() {
      _isCapturingGps = true;
      _gpsError = null;
    });

    try {
      final permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        final requested = await Geolocator.requestPermission();
        if (requested == LocationPermission.denied) {
          setState(() {
            _isCapturingGps = false;
            _gpsError = 'Permission denied';
          });
          return;
        }
      }

      final position = await Geolocator.getCurrentPosition(
        desiredAccuracy: LocationAccuracy.medium,
      );
      setState(() {
        _latitude = position.latitude;
        _longitude = position.longitude;
        _gpsCaptured = true;
        _isCapturingGps = false;
      });
    } catch (e) {
      setState(() {
        _isCapturingGps = false;
        _gpsError = 'Location unavailable';
      });
    }
  }

  void _onNext() {
    if (!_isValid) return;
    context.read<RegistrationNotifier>().updateFarmDetails(
      farmingType: _farmingType,
      totalLandHectares: _totalLandCtrl.text.trim(),
      cultivatedHectares: _cultivatedCtrl.text.trim(),
      primaryCrop: _primaryCrop,
      secondaryCrops: _selectedSecondaryCrops.toList(),
      latitude: _latitude,
      longitude: _longitude,
    );
    context.read<RegistrationNotifier>().setStep(7);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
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
                    const Text(
                      'Farming Type',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 8),
                    SegmentedButton<String>(
                      segments: const [
                        ButtonSegment(
                          value: 'SUBSISTENCE',
                          label: Text('Subsistence'),
                        ),
                        ButtonSegment(
                          value: 'COMMERCIAL',
                          label: Text('Commercial'),
                        ),
                      ],
                      emptySelectionAllowed: true,
                      selected:
                          _farmingType != null ? {_farmingType!} : {},
                      onSelectionChanged: (selected) {
                        setState(() => _farmingType = selected.first);
                      },
                    ),
                    const SizedBox(height: 16),
                    TextFormField(
                      controller: _totalLandCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Total Land Size (hectares)',
                        border: OutlineInputBorder(),
                        suffixText: 'ha',
                      ),
                      keyboardType:
                          const TextInputType.numberWithOptions(decimal: true),
                      inputFormatters: [
                        FilteringTextInputFormatter.allow(
                          RegExp(r'^\d*\.?\d*'),
                        ),
                      ],
                      validator: (v) {
                        if (v == null || v.trim().isEmpty) return 'Required';
                        if (double.tryParse(v.trim()) == null) {
                          return 'Enter a valid number';
                        }
                        return null;
                      },
                    ),
                    const SizedBox(height: 4),
                    const Text(
                      'Total land you own or have access to.',
                      style: TextStyle(
                        fontSize: 12,
                        color: AgroColors.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 16),
                    TextFormField(
                      controller: _cultivatedCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Cultivated Hectares',
                        border: OutlineInputBorder(),
                        suffixText: 'ha',
                      ),
                      keyboardType:
                          const TextInputType.numberWithOptions(decimal: true),
                      inputFormatters: [
                        FilteringTextInputFormatter.allow(
                          RegExp(r'^\d*\.?\d*'),
                        ),
                      ],
                      validator: _validateCultivated,
                    ),
                    const SizedBox(height: 16),
                    DropdownButtonFormField<String>(
                      initialValue: _primaryCrop,
                      decoration: const InputDecoration(
                        labelText: 'Primary Crop',
                        border: OutlineInputBorder(),
                      ),
                      items: _crops
                          .map((c) => DropdownMenuItem(
                                value: c,
                                child: Text(c),
                              ),)
                          .toList(),
                      onChanged: (v) {
                        setState(() => _primaryCrop = v);
                      },
                    ),
                    const SizedBox(height: 16),
                    const Text(
                      'Additional Crops (optional)',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: _crops.map((crop) {
                        final isSelected =
                            _selectedSecondaryCrops.contains(crop);
                        return FilterChip(
                          label: Text(crop),
                          selected: isSelected,
                          onSelected: (selected) {
                            setState(() {
                              if (selected) {
                                _selectedSecondaryCrops.add(crop);
                              } else {
                                _selectedSecondaryCrops.remove(crop);
                              }
                            });
                          },
                        );
                      }).toList(),
                    ),
                    const SizedBox(height: 20),
                    // GPS section
                    Container(
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(color: AgroColors.cardBorder),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Row(
                            children: [
                              Icon(Icons.location_on_rounded,
                                  color: AgroColors.primary,),
                              SizedBox(width: 8),
                              Text(
                                'GPS Location',
                                style: TextStyle(
                                  fontWeight: FontWeight.w700,
                                  fontSize: 15,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          if (_gpsCaptured && _latitude != null) ...[
                            Row(
                              children: [
                                const Icon(Icons.check_circle_rounded,
                                    color: AgroColors.success, size: 20,),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    'Location captured: ${_latitude!.toStringAsFixed(6)}, ${_longitude!.toStringAsFixed(6)}',
                                    style: const TextStyle(fontSize: 13),
                                  ),
                                ),
                              ],
                            ),
                          ] else if (_gpsError != null) ...[
                            Text(
                              '$_gpsError — you can skip this for now',
                              style: const TextStyle(
                                fontSize: 13,
                                color: AgroColors.textSecondary,
                              ),
                            ),
                          ] else ...[
                            const Text(
                              'Capture your farm location for verification.',
                              style: TextStyle(
                                fontSize: 13,
                                color: AgroColors.textSecondary,
                              ),
                            ),
                          ],
                          const SizedBox(height: 8),
                          OutlinedButton.icon(
                            onPressed: _isCapturingGps ? null : _captureGps,
                            icon: _isCapturingGps
                                ? const SizedBox(
                                    height: 16,
                                    width: 16,
                                    child: CircularProgressIndicator(
                                        strokeWidth: 2,),
                                  )
                                : const Icon(Icons.my_location_rounded),
                            label: Text(_gpsCaptured
                                ? 'Recapture GPS'
                                : 'Capture GPS Location',),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
              child: SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed: _isValid ? _onNext : null,
                  child: const Text('Next'),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
