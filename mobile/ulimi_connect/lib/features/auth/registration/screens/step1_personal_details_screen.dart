import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../../../core/formatters/nrc_formatter.dart';
import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

class Step1PersonalDetailsScreen extends StatefulWidget {
  const Step1PersonalDetailsScreen({super.key});

  @override
  State<Step1PersonalDetailsScreen> createState() =>
      _Step1PersonalDetailsScreenState();
}

class _Step1PersonalDetailsScreenState
    extends State<Step1PersonalDetailsScreen> {
  final _formKey = GlobalKey<FormState>();
  final _firstNameCtrl = TextEditingController();
  final _lastNameCtrl = TextEditingController();
  final _nrcCtrl = TextEditingController();

  String? _selectedGender;
  DateTime? _selectedDob;
  bool _isCheckingNrc = false;
  String? _nrcError;

  @override
  void initState() {
    super.initState();
    final draft = context.read<RegistrationNotifier>().draft;
    if (draft.firstName != null) _firstNameCtrl.text = draft.firstName!;
    if (draft.lastName != null) _lastNameCtrl.text = draft.lastName!;
    if (draft.nrcNumber != null) _nrcCtrl.text = draft.nrcNumber!;
    _selectedGender = draft.gender;
    _selectedDob = draft.dateOfBirth;
  }

  @override
  void dispose() {
    _firstNameCtrl.dispose();
    _lastNameCtrl.dispose();
    _nrcCtrl.dispose();
    super.dispose();
  }

  static final _nrcRegex = RegExp(r'^\d{6}/\d{2}/\d$');

  bool get _isValid => _firstNameCtrl.text.trim().isNotEmpty &&
        _lastNameCtrl.text.trim().isNotEmpty &&
        _selectedGender != null &&
        _selectedDob != null &&
        _nrcRegex.hasMatch(_nrcCtrl.text.trim());

  Future<void> _selectDate() async {
    final now = DateTime.now();
    final minDate = DateTime(now.year - 100, now.month, now.day);
    final maxDate = DateTime(now.year - 18, now.month, now.day);

    final picked = await showDatePicker(
      context: context,
      initialDate: _selectedDob ?? DateTime(now.year - 25, now.month, now.day),
      firstDate: minDate,
      lastDate: maxDate,
    );

    if (picked != null) {
      setState(() => _selectedDob = picked);
    }
  }

  Future<void> _onNext() async {
    if (!_formKey.currentState!.validate()) return;
    if (!_isValid) return;

    setState(() {
      _isCheckingNrc = true;
      _nrcError = null;
    });

    final notifier = context.read<RegistrationNotifier>();
    final isDuplicate = await notifier.checkNrcDuplicate(_nrcCtrl.text.trim());

    if (!mounted) return;

    if (isDuplicate) {
      setState(() {
        _isCheckingNrc = false;
        _nrcError = 'duplicate';
      });
      return;
    }

    notifier
      ..updatePersonalDetails(
        firstName: _firstNameCtrl.text.trim(),
        lastName: _lastNameCtrl.text.trim(),
        gender: _selectedGender,
        dateOfBirth: _selectedDob,
        nrcNumber: _nrcCtrl.text.trim(),
      )
      ..setStep(4);
    setState(() => _isCheckingNrc = false);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      body: SafeArea(
        child: Form(
          key: _formKey,
          child: Column(
            children: [
              Expanded(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      TextFormField(
                        controller: _firstNameCtrl,
                        decoration: const InputDecoration(
                          labelText: 'First Name',
                          border: OutlineInputBorder(),
                        ),
                        textCapitalization: TextCapitalization.words,
                        onChanged: (_) => setState(() {}),
                        validator: (v) {
                          if (v == null || v.trim().isEmpty) {
                            return 'First name is required';
                          }
                          if (!RegExp(r'^[a-zA-Z\s]+$').hasMatch(v.trim())) {
                            return 'Letters only';
                          }
                          return null;
                        },
                      ),
                      const SizedBox(height: 16),
                      TextFormField(
                        controller: _lastNameCtrl,
                        decoration: const InputDecoration(
                          labelText: 'Last Name',
                          border: OutlineInputBorder(),
                        ),
                        textCapitalization: TextCapitalization.words,
                        onChanged: (_) => setState(() {}),
                        validator: (v) {
                          if (v == null || v.trim().isEmpty) {
                            return 'Last name is required';
                          }
                          if (!RegExp(r'^[a-zA-Z\s]+$').hasMatch(v.trim())) {
                            return 'Letters only';
                          }
                          return null;
                        },
                      ),
                      const SizedBox(height: 16),
                      const Text(
                        'Gender',
                        style: TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: AgroColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 8),
                      SegmentedButton<String>(
                        segments: const [
                          ButtonSegment(value: 'M', label: Text('Male')),
                          ButtonSegment(value: 'F', label: Text('Female')),
                          ButtonSegment(value: 'O', label: Text('Other')),
                        ],
                        emptySelectionAllowed: true,
                        selected: _selectedGender != null
                            ? {_selectedGender!}
                            : {},
                        onSelectionChanged: (selected) {
                          setState(() => _selectedGender = selected.first);
                        },
                      ),
                      const SizedBox(height: 16),
                      InkWell(
                        onTap: _selectDate,
                        child: InputDecorator(
                          decoration: const InputDecoration(
                            labelText: 'Date of Birth',
                            border: OutlineInputBorder(),
                            suffixIcon: Icon(Icons.calendar_today_rounded),
                          ),
                          child: Text(
                            _selectedDob != null
                                ? '${_selectedDob!.day.toString().padLeft(2, '0')}/'
                                    '${_selectedDob!.month.toString().padLeft(2, '0')}/'
                                    '${_selectedDob!.year}'
                                : 'Select date (must be 18+)',
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      TextFormField(
                        controller: _nrcCtrl,
                        decoration: InputDecoration(
                          labelText: 'NRC Number',
                          hintText: '000000/00/0',
                          border: const OutlineInputBorder(),
                          errorText: _nrcError == 'duplicate'
                              ? 'An account with this NRC already exists.'
                              : null,
                        ),
                        keyboardType: TextInputType.number,
                        inputFormatters: [
                          FilteringTextInputFormatter.digitsOnly,
                          NrcInputFormatter(),
                        ],
                        onChanged: (_) => setState(() {
                          if (_nrcError != null) _nrcError = null;
                        }),
                        validator: (v) {
                          if (v == null || v.trim().isEmpty) {
                            return 'NRC number is required';
                          }
                          if (!_nrcRegex.hasMatch(v.trim())) {
                            return 'Enter a valid 9-digit NRC (000000/00/0)';
                          }
                          return null;
                        },
                      ),
                      if (_nrcError == 'duplicate') ...[
                        const SizedBox(height: 8),
                        Row(
                          children: [
                            const Text(
                              'If this is you, ',
                              style: TextStyle(color: AgroColors.textSecondary),
                            ),
                            TextButton(
                              onPressed: () {
                                Navigator.of(context).pop();
                              },
                              child: const Text('Sign In'),
                            ),
                          ],
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              // Next button
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
                child: SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _isValid && !_isCheckingNrc ? _onNext : null,
                    child: _isCheckingNrc
                        ? const SizedBox(
                            height: 20,
                            width: 20,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              valueColor: AlwaysStoppedAnimation<Color>(
                                Colors.white,
                              ),
                            ),
                          )
                        : const Text('Next'),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
}
