import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

const _banks = [
  'Zanaco',
  'FNB Zambia',
  'Stanbic Bank',
  'Standard Chartered',
  'Absa Bank Zambia',
  'Atlas Mara',
  'Indo Zambia Bank',
  'Access Bank',
  'First Alliance Bank',
  'Other',
];

class Step5PaymentDetailsScreen extends StatefulWidget {
  const Step5PaymentDetailsScreen({super.key});

  @override
  State<Step5PaymentDetailsScreen> createState() =>
      _Step5PaymentDetailsScreenState();
}

class _Step5PaymentDetailsScreenState extends State<Step5PaymentDetailsScreen>
    with SingleTickerProviderStateMixin {
  late TabController _tabController;
  final _emailCtrl = TextEditingController();
  final _mobileMoneyCtrl = TextEditingController();
  final _bankAccountCtrl = TextEditingController();
  String? _selectedBank;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);
    final draft = context.read<RegistrationNotifier>().draft;
    if (draft.email != null) _emailCtrl.text = draft.email!;
    if (draft.mobileMoneyNumber != null) {
      _mobileMoneyCtrl.text = draft.mobileMoneyNumber!;
    }
    if (draft.bankName != null) _selectedBank = draft.bankName;
    if (draft.bankAccountNumber != null) {
      _bankAccountCtrl.text = draft.bankAccountNumber!;
    }
    // Default to the previously selected tab
    if (draft.payoutMethod == 'bank_transfer') {
      _tabController.index = 1;
    }
    _tabController.addListener(() {
      setState(() {});
    });
  }

  @override
  void dispose() {
    _tabController.dispose();
    _emailCtrl.dispose();
    _mobileMoneyCtrl.dispose();
    _bankAccountCtrl.dispose();
    super.dispose();
  }

  bool get _isMobileMoney => _tabController.index == 0;

  void _onNext() {
    context.read<RegistrationNotifier>().updatePaymentDetails(
          payoutMethod: _isMobileMoney ? 'mobile_money' : 'bank_transfer',
          email: _emailCtrl.text.trim(),
          mobileMoneyNumber: _mobileMoneyCtrl.text.trim(),
          bankName: _selectedBank,
          bankAccountNumber: _bankAccountCtrl.text.trim(),
        );
    context.read<RegistrationNotifier>().setStep(8);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: const Color(0xFFF8FAFC),
        body: SafeArea(
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                child: TextFormField(
                  controller: _emailCtrl,
                  keyboardType: TextInputType.emailAddress,
                  decoration: const InputDecoration(
                    labelText: 'Email (optional)',
                    hintText: 'farmer@example.com',
                    border: OutlineInputBorder(),
                    contentPadding:
                        EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.all(20),
                child: Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: AgroColors.primaryLight,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: const Text(
                    'Add at least one payment method so buyers can pay you.',
                    style: TextStyle(
                        fontSize: 13, color: AgroColors.textPrimary,),
                  ),
                ),
              ),
              TabBar(
                controller: _tabController,
                labelColor: AgroColors.primary,
                unselectedLabelColor: AgroColors.textSecondary,
                indicatorColor: AgroColors.primary,
                tabs: const [
                  Tab(text: 'Mobile Money'),
                  Tab(text: 'Bank Account'),
                ],
              ),
              Expanded(
                child: TabBarView(
                  controller: _tabController,
                  children: [
                    // Mobile Money tab
                    SingleChildScrollView(
                      padding: const EdgeInsets.all(20),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          const Text(
                            'Mobile Money Number',
                            style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: AgroColors.textSecondary,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Row(
                            children: [
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                  vertical: 16,
                                ),
                                decoration: BoxDecoration(
                                  color: AgroColors.primaryLight,
                                  borderRadius: const BorderRadius.horizontal(
                                    left: Radius.circular(4),
                                  ),
                                  border:
                                      Border.all(color: AgroColors.cardBorder),
                                ),
                                child: const Text(
                                  '+260',
                                  style: TextStyle(
                                      fontWeight: FontWeight.w700,),
                                ),
                              ),
                              Expanded(
                                child: TextFormField(
                                  controller: _mobileMoneyCtrl,
                                  keyboardType: TextInputType.phone,
                                  inputFormatters: [
                                    FilteringTextInputFormatter.digitsOnly,
                                    LengthLimitingTextInputFormatter(9),
                                  ],
                                  decoration: const InputDecoration(
                                    hintText: '971234567',
                                    border: OutlineInputBorder(),
                                    contentPadding: EdgeInsets.symmetric(
                                      horizontal: 16,
                                      vertical: 16,
                                    ),
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          const Text(
                            'MTN MoMo or Airtel Money.',
                            style: TextStyle(
                              fontSize: 12,
                              color: AgroColors.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    // Bank Account tab
                    SingleChildScrollView(
                      padding: const EdgeInsets.all(20),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          DropdownButtonFormField<String>(
                            initialValue: _selectedBank,
                            decoration: const InputDecoration(
                              labelText: 'Bank Name',
                              border: OutlineInputBorder(),
                            ),
                            items: _banks
                                .map((b) => DropdownMenuItem(
                                      value: b,
                                      child: Text(b),
                                    ),)
                                .toList(),
                            onChanged: (v) {
                              setState(() => _selectedBank = v);
                            },
                          ),
                          const SizedBox(height: 16),
                          TextFormField(
                            controller: _bankAccountCtrl,
                            decoration: const InputDecoration(
                              labelText: 'Account Number',
                              border: OutlineInputBorder(),
                            ),
                            keyboardType: TextInputType.number,
                            inputFormatters: [
                              FilteringTextInputFormatter.digitsOnly,
                            ],
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
                child: SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _onNext,
                    child: const Text('Review & Submit'),
                  ),
                ),
              ),
            ],
          ),
        ),
      );
}
