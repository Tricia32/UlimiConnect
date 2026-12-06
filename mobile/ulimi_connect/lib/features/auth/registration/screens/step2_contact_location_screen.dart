import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

class Step2ContactLocationScreen extends StatefulWidget {
  const Step2ContactLocationScreen({super.key});

  @override
  State<Step2ContactLocationScreen> createState() =>
      _Step2ContactLocationScreenState();
}

class _Step2ContactLocationScreenState
    extends State<Step2ContactLocationScreen> {
  final _villageCtrl = TextEditingController();
  final _wardCtrl = TextEditingController();

  // Province
  List<Map<String, dynamic>> _provinces = [];
  bool _loadingProvinces = true;
  String? _selectedProvinceId;
  String? _selectedProvinceName;

  // District
  List<Map<String, dynamic>> _districts = [];
  bool _loadingDistricts = false;
  String? _selectedDistrictId;
  String? _selectedDistrictName;

  // Camp
  List<Map<String, dynamic>> _camps = [];
  bool _loadingCamps = false;
  String? _selectedCampId;
  String? _selectedCampName;

  @override
  void initState() {
    super.initState();
    final draft = context.read<RegistrationNotifier>().draft;
    _selectedProvinceId = draft.provinceId;
    _selectedProvinceName = draft.province;
    _selectedDistrictId = draft.districtId;
    _selectedDistrictName = draft.district;
    _selectedCampId = draft.campId;
    _selectedCampName = draft.campExtension;
    if (draft.village != null) _villageCtrl.text = draft.village!;
    if (draft.ward != null) _wardCtrl.text = draft.ward!;
    _loadProvinces();
  }

  @override
  void dispose() {
    _villageCtrl.dispose();
    _wardCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadProvinces() async {
    setState(() => _loadingProvinces = true);
    final notifier = context.read<RegistrationNotifier>();
    final provinces = await notifier.fetchProvinces();
    if (!mounted) return;
    setState(() {
      _provinces = provinces;
      _loadingProvinces = false;
    });
    // Restore previously selected province
    if (_selectedProvinceId != null) {
      _loadDistricts(_selectedProvinceId!);
    }
  }

  Future<void> _loadDistricts(String provinceId) async {
    setState(() {
      _loadingDistricts = true;
      _districts = [];
      _camps = [];
      _selectedDistrictId = null;
      _selectedDistrictName = null;
      _selectedCampId = null;
      _selectedCampName = null;
    });
    final notifier = context.read<RegistrationNotifier>();
    final districts = await notifier.fetchDistricts(provinceId);
    if (!mounted) return;
    setState(() {
      _districts = districts;
      _loadingDistricts = false;
    });
    // Restore previously selected district
    if (_selectedDistrictId != null) {
      _loadCamps(_selectedDistrictId!);
    }
  }

  Future<void> _loadCamps(String districtId) async {
    setState(() {
      _loadingCamps = true;
      _camps = [];
      _selectedCampId = null;
      _selectedCampName = null;
    });
    final notifier = context.read<RegistrationNotifier>();
    final camps = await notifier.fetchCamps(districtId);
    if (!mounted) return;
    setState(() {
      _camps = camps;
      _loadingCamps = false;
    });
  }

  bool get _isValid =>
      _selectedProvinceId != null &&
      _selectedDistrictId != null &&
      _selectedCampId != null;

  void _onNext() {
    if (!_isValid) return;
    context.read<RegistrationNotifier>().updateContactLocation(
          provinceId: _selectedProvinceId,
          province: _selectedProvinceName,
          districtId: _selectedDistrictId,
          district: _selectedDistrictName,
          campId: _selectedCampId,
          campExtension: _selectedCampName,
          village: _villageCtrl.text.trim(),
          ward: _wardCtrl.text.trim(),
        );
    context.read<RegistrationNotifier>().setStep(6);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: AgroColors.background,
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
                        'Where is your farm located?',
                        style: TextStyle(
                          fontSize: 24,
                          fontWeight: FontWeight.w800,
                          color: AgroColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 4),
                      const Text(
                        'Select your province, district, and camp.',
                        style: TextStyle(
                          fontSize: 14,
                          color: AgroColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 20),

                      // Province -------------------------------------------------
                      _loadingProvinces
                          ? const Center(
                              child: Padding(
                                padding: EdgeInsets.all(16),
                                child: CircularProgressIndicator(
                                    strokeWidth: 2),
                              ),
                            )
                          : DropdownButtonFormField<String>(
                              value: _selectedProvinceId,
                              decoration: const InputDecoration(
                                labelText: 'Province',
                                border: OutlineInputBorder(),
                              ),
                              items: _provinces
                                  .map((p) => DropdownMenuItem(
                                        value: p['id']?.toString(),
                                        child: Text(
                                            p['name']?.toString() ?? ''),
                                      ))
                                  .toList(),
                              onChanged: (v) {
                                if (v == null) return;
                                final province = _provinces.firstWhere(
                                    (p) => p['id']?.toString() == v);
                                setState(() {
                                  _selectedProvinceId = v;
                                  _selectedProvinceName =
                                      province['name']?.toString();
                                });
                                _loadDistricts(v);
                              },
                            ),
                      const SizedBox(height: 16),

                      // District ------------------------------------------------
                      if (_selectedProvinceId != null)
                        _loadingDistricts
                            ? const Center(
                                child: Padding(
                                  padding: EdgeInsets.all(16),
                                  child: CircularProgressIndicator(
                                      strokeWidth: 2),
                                ),
                              )
                            : DropdownButtonFormField<String>(
                                value: _selectedDistrictId,
                                decoration: const InputDecoration(
                                  labelText: 'District',
                                  border: OutlineInputBorder(),
                                ),
                                items: _districts
                                    .map((d) => DropdownMenuItem(
                                          value: d['id']?.toString(),
                                          child: Text(
                                              d['name']?.toString() ?? ''),
                                        ))
                                    .toList(),
                                onChanged: (v) {
                                  if (v == null) return;
                                  final district = _districts.firstWhere(
                                      (d) => d['id']?.toString() == v);
                                  setState(() {
                                    _selectedDistrictId = v;
                                    _selectedDistrictName =
                                        district['name']?.toString();
                                  });
                                  _loadCamps(v);
                                },
                              ),
                      if (_selectedProvinceId != null)
                        const SizedBox(height: 16),

                      // Camp ----------------------------------------------------
                      if (_selectedDistrictId != null)
                        _loadingCamps
                            ? const Center(
                                child: Padding(
                                  padding: EdgeInsets.all(16),
                                  child: CircularProgressIndicator(
                                      strokeWidth: 2),
                                ),
                              )
                            : DropdownButtonFormField<String>(
                                value: _selectedCampId,
                                decoration: const InputDecoration(
                                  labelText: 'Camp / Extension Area *',
                                  border: OutlineInputBorder(),
                                ),
                                items: _camps
                                    .map((c) => DropdownMenuItem(
                                          value: c['id']?.toString(),
                                          child: Text(
                                              c['name']?.toString() ?? ''),
                                        ))
                                    .toList(),
                                onChanged: (v) {
                                  if (v == null) return;
                                  final camp = _camps.firstWhere(
                                      (c) => c['id']?.toString() == v);
                                  setState(() {
                                    _selectedCampId = v;
                                    _selectedCampName =
                                        camp['name']?.toString();
                                  });
                                },
                              ),
                      if (_selectedDistrictId != null)
                        const SizedBox(height: 16),

                      // Village (optional) -------------------------------------
                      TextFormField(
                        controller: _villageCtrl,
                        decoration: const InputDecoration(
                          labelText: 'Village (optional)',
                          border: OutlineInputBorder(),
                        ),
                      ),
                      const SizedBox(height: 16),

                      // Ward (optional) ----------------------------------------
                      TextFormField(
                        controller: _wardCtrl,
                        decoration: const InputDecoration(
                          labelText: 'Ward (optional)',
                          border: OutlineInputBorder(),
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
