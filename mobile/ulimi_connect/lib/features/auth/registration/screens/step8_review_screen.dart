import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

class Step8ReviewScreen extends StatefulWidget {
  const Step8ReviewScreen({super.key});

  @override
  State<Step8ReviewScreen> createState() => _Step8ReviewScreenState();
}

class _Step8ReviewScreenState extends State<Step8ReviewScreen> {
  bool _submitting = false;

  Future<void> _submit() async {
    setState(() => _submitting = true);
    final notifier = context.read<RegistrationNotifier>();
    final result = await notifier.submitRegistration();
    if (!mounted) return;
    setState(() => _submitting = false);

    if (result['success'] == true) {
      final farmerId = result['farmerId']?.toString() ?? '';
      notifier.reset();
      Navigator.of(context).pushReplacement(
        MaterialPageRoute(
          builder: (_) => _RegistrationCompleteView(
            farmerId: farmerId,
          ),
        ),
      );
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(result['error']?.toString() ?? 'Registration failed'),
          backgroundColor: AgroColors.error,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = context.watch<RegistrationNotifier>().draft;
    final name = '${d.firstName ?? ''} ${d.lastName ?? ''}'.trim();
    final payoutLabel =
        d.payoutMethod == 'bank_transfer' ? 'Bank Transfer' : 'Mobile Money';

    return Scaffold(
      resizeToAvoidBottomInset: false,
      body: SafeArea(
        child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text('Review your details',
              style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                  color: AgroColors.textPrimary,),),
          const SizedBox(height: 4),
          const Text('Please verify everything is correct before submitting.',
              style:
                  TextStyle(fontSize: 13, color: AgroColors.textSecondary),),
          const SizedBox(height: 20),

          _Section(title: 'Identity', children: [
            _Row(label: 'Name', value: name),
            _Row(label: 'Gender', value: d.gender ?? '—'),
            if (d.dateOfBirth != null)
              _Row(
                  label: 'Date of Birth',
                  value:
                      d.dateOfBirth!.toIso8601String().split('T').first,),
            _Row(label: 'NRC', value: d.nrcNumber ?? '—'),
          ],),
          _Section(title: 'Contact', children: [
            _Row(label: 'Phone', value: d.phoneNumber ?? '—'),
            _Row(label: 'Province', value: d.province ?? '—'),
            _Row(label: 'District', value: d.district ?? '—'),
            if ((d.campExtension ?? '').isNotEmpty)
              _Row(label: 'Camp', value: d.campExtension!),
            if ((d.village ?? '').isNotEmpty)
              _Row(label: 'Village', value: d.village!),
            if ((d.ward ?? '').isNotEmpty) _Row(label: 'Ward', value: d.ward!),
          ],),
          _Section(title: 'Farm', children: [
            _Row(label: 'Farming Type', value: d.farmingType ?? '—'),
            _Row(label: 'Total Land', value: '${d.totalLandHectares ?? '0'} ha'),
            _Row(label: 'Cultivated',
                value: '${d.cultivatedHectares ?? '0'} ha',),
            _Row(label: 'Primary Crop', value: d.primaryCrop ?? '—'),
            if (d.secondaryCrops.isNotEmpty)
              _Row(label: 'Secondary', value: d.secondaryCrops.join(', ')),
          ],),
          _Section(title: 'Payment', children: [
            _Row(label: 'Payout Method', value: payoutLabel),
            if ((d.email ?? '').isNotEmpty)
              _Row(label: 'Email', value: d.email!),
            if ((d.mobileMoneyNumber ?? '').isNotEmpty)
              _Row(label: 'Mobile Money', value: d.mobileMoneyNumber!),
            if ((d.bankName ?? '').isNotEmpty)
              _Row(label: 'Bank', value: d.bankName!),
            if ((d.bankAccountNumber ?? '').isNotEmpty)
              _Row(label: 'Account', value: d.bankAccountNumber!),
          ],),
          if (d.faceEmbedding.isNotEmpty)
            const _Section(title: 'Face ID', children: [
              _Row(label: 'Status', value: 'Captured'),
            ],),
          const SizedBox(height: 24),

          SizedBox(
            width: double.infinity,
            child: FilledButton(
              onPressed: _submitting ? null : _submit,
              style: FilledButton.styleFrom(
                backgroundColor: AgroColors.success,
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),),
              ),
              child: _submitting
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: Colors.white,),)
                  : const Text('Submit Registration',
                      style: TextStyle(
                          fontWeight: FontWeight.w700, fontSize: 15,),),
            ),
          ),
        ],
      ),
      ),
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.children});
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title,
                style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: AgroColors.primary,),),
            const SizedBox(height: 8),
            ...children,
          ],
        ),
      );
}

class _Row extends StatelessWidget {
  const _Row({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(
          children: [
            SizedBox(
                width: 110,
                child: Text(label,
                    style: const TextStyle(
                        color: AgroColors.textSecondary, fontSize: 13,),),),
            Expanded(
                child: Text(value.isNotEmpty ? value : '—',
                    style: const TextStyle(
                        color: AgroColors.textPrimary,
                        fontSize: 13,
                        fontWeight: FontWeight.w600,),),),
          ],
        ),
      );
}

class _RegistrationCompleteView extends StatelessWidget {
  const _RegistrationCompleteView({required this.farmerId});
  final String farmerId;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.check_circle_rounded,
                    color: AgroColors.success, size: 72,),
                const SizedBox(height: 20),
                const Text('Registration Submitted!',
                    style: TextStyle(
                        fontSize: 24,
                        fontWeight: FontWeight.w800,
                        color: AgroColors.textPrimary,),),
                if (farmerId.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 12,
                      vertical: 6,
                    ),
                    decoration: BoxDecoration(
                      color: AgroColors.primaryLight,
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      'Farmer ID: $farmerId',
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                        color: AgroColors.primary,
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: 8),
                const Text(
                  'Your registration has been submitted for review. '
                  'Please wait for your Camp Extension Officer to approve '
                  'your account before signing in.',
                  textAlign: TextAlign.center,
                  style:
                      TextStyle(fontSize: 14, color: AgroColors.textSecondary),
                ),
                const SizedBox(height: 32),
                FilledButton(
                  onPressed: () => Navigator.of(context).popUntil((r) => r.isFirst),
                  style: FilledButton.styleFrom(
                    backgroundColor: AgroColors.primary,
                    padding: const EdgeInsets.symmetric(
                        horizontal: 32, vertical: 14,),
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),),
                  ),
                  child: const Text('Done',
                      style: TextStyle(
                          fontWeight: FontWeight.w700, fontSize: 15,),),
                ),
              ],
            ),
          ),
        ),
      );
}
