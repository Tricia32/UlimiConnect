import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/network/sync_service.dart';
import '../../core/theme.dart';

class SyncBadge extends StatefulWidget {
  const SyncBadge({super.key, required this.syncService});

  final SyncService syncService;

  @override
  State<SyncBadge> createState() => _SyncBadgeState();
}

class _SyncBadgeState extends State<SyncBadge> {
  int _pending = 0;
  StreamSubscription<int>? _sub;

  @override
  void initState() {
    super.initState();
    _pending = widget.syncService.pendingCount;
    _sub = widget.syncService.onPendingCountChanged.listen((count) {
      if (!mounted) return;
      setState(() => _pending = count);
    });
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_pending == 0) {
      return const Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.cloud_done_rounded, size: 14, color: AgroColors.success),
          SizedBox(width: 4),
          Text('Synced', style: TextStyle(fontSize: 11, color: AgroColors.success, fontWeight: FontWeight.w600)),
        ],
      );
    }
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(Icons.sync_rounded, size: 14, color: AgroColors.primary),
        const SizedBox(width: 4),
        Text('$_pending pending',
            style: const TextStyle(fontSize: 11, color: AgroColors.primary, fontWeight: FontWeight.w600)),
      ],
    );
  }
}
