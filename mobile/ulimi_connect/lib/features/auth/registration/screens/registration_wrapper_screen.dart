import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';
import 'step0_phone_password_screen.dart';
import 'step1_personal_details_screen.dart';
import 'step2_contact_location_screen.dart';
import 'step2_otp_screen.dart';
import 'step3_farm_details_screen.dart';
import 'step5_payment_details_screen.dart';
import 'step6_photo_screen.dart';
import 'step8_review_screen.dart';

const _stepNames = [
  'Phone',
  'Verify',
  'Identity',
  'Face ID',
  'Location',
  'Farm',
  'Payout',
  'Review',
];

class RegistrationWrapperScreen extends StatefulWidget {
  const RegistrationWrapperScreen({super.key});

  @override
  State<RegistrationWrapperScreen> createState() =>
      _RegistrationWrapperScreenState();
}

class _RegistrationWrapperScreenState extends State<RegistrationWrapperScreen> {
  final _pageController = PageController();
  RegistrationNotifier? _notifier;

  @override
  void initState() {
    super.initState();
    _notifier = context.read<RegistrationNotifier>();
    _notifier?.addListener(_onStepChanged);
  }

  void _onStepChanged() {
    if (!mounted) return;
    final targetPage = _notifier!.draft.currentStep - 1;
    if (_pageController.hasClients) {
      final currentPage = _pageController.page?.round() ?? 0;
      if (currentPage != targetPage) {
        _pageController.animateToPage(
          targetPage,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeInOut,
        );
      }
    }
  }

  @override
  void dispose() {
    _notifier?.removeListener(_onStepChanged);
    _pageController.dispose();
    super.dispose();
  }

  void _goToStep(int step) {
    context.read<RegistrationNotifier>().setStep(step);
    // Animation is handled by _onStepChanged
  }

  void _goBack() {
    final notifier = context.read<RegistrationNotifier>();
    if (notifier.draft.currentStep <= 1) {
      showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Cancel registration?'),
          content: const Text('Your progress will be lost.'),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Stay'),
            ),
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              style: TextButton.styleFrom(foregroundColor: AgroColors.error),
              child: const Text('Cancel Registration'),
            ),
          ],
        ),
      ).then((confirmed) {
        if (confirmed ?? false) {
          notifier.reset();
          if (mounted) {
            Navigator.of(context).pop();
          }
        }
      });
    } else {
      _goToStep(notifier.draft.currentStep - 1);
    }
  }

  @override
  Widget build(BuildContext context) {
    final notifier = context.watch<RegistrationNotifier>();
    final currentStep = notifier.draft.currentStep;
    final totalSteps = _stepNames.length;

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      appBar: AppBar(
        backgroundColor: AgroColors.primary,
        leading: IconButton(
          icon: const Icon(Icons.chevron_left, color: Colors.white),
          onPressed: _goBack,
        ),
        title: Text(
          'Step $currentStep of $totalSteps — ${_stepNames[currentStep - 1]}',
          style: const TextStyle(
            color: Colors.white,
            fontWeight: FontWeight.w700,
            fontSize: 16,
          ),
        ),
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceEvenly,
              children: List.generate(totalSteps, (i) {
                final stepNum = i + 1;
                final isCompleted = stepNum < currentStep;
                final isCurrent = stepNum == currentStep;
                return Container(
                  width: 24,
                  height: 24,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: isCompleted
                        ? AgroColors.primary
                        : isCurrent
                            ? AgroColors.golden
                            : Colors.grey.shade300,
                  ),
                  child: Center(
                    child: isCompleted
                        ? const Icon(Icons.check_rounded,
                            color: Colors.white, size: 14,)
                        : Text(
                            '$stepNum',
                            style: TextStyle(
                              color: isCurrent
                                  ? Colors.white
                                  : Colors.grey.shade600,
                              fontWeight: FontWeight.w700,
                              fontSize: 10,
                            ),
                          ),
                  ),
                );
              }),
            ),
          ),
          Expanded(
            child: PageView(
              controller: _pageController,
              physics: const NeverScrollableScrollPhysics(),
              children: const [
                Step0PhonePasswordScreen(),
                Step2OtpScreen(),
                Step1PersonalDetailsScreen(),
                Step6PhotoScreen(),
                Step2ContactLocationScreen(),
                Step3FarmDetailsScreen(),
                Step5PaymentDetailsScreen(),
                Step8ReviewScreen(),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
