import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/network/connectivity_helper.dart';
import '../../core/theme.dart';

class OfflineBanner extends StatefulWidget {
  const OfflineBanner({super.key});

  @override
  State<OfflineBanner> createState() => _OfflineBannerState();
}

class _OfflineBannerState extends State<OfflineBanner>
    with SingleTickerProviderStateMixin {
  bool _offline = false;
  StreamSubscription<bool>? _sub;
  late final AnimationController _anim;
  late final Animation<double> _slide;

  @override
  void initState() {
    super.initState();
    _anim = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 300),
    );
    _slide = CurvedAnimation(parent: _anim, curve: Curves.easeInOut);
    _checkNow();
    _sub = ConnectivityHelper.stream.listen((connected) {
      if (!mounted) return;
      setState(() => _offline = !connected);
      if (connected) {
        _anim.reverse();
      } else {
        _anim.forward();
      }
    });
  }

  Future<void> _checkNow() async {
    final connected = await ConnectivityHelper.isConnected();
    if (!mounted) return;
    setState(() => _offline = !connected);
    if (!connected) _anim.forward();
  }

  @override
  void dispose() {
    _sub?.cancel();
    _anim.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (!_offline) return const SizedBox.shrink();
    return SizeTransition(
      sizeFactor: _slide,
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        color: AgroColors.error.withValues(alpha: 0.12),
        child: const Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.cloud_off_rounded, size: 16, color: AgroColors.error),
            SizedBox(width: 8),
            Text(
              'No internet — changes saved locally',
              style: TextStyle(fontSize: 12, color: AgroColors.error, fontWeight: FontWeight.w600),
            ),
          ],
        ),
      ),
    );
  }
}
