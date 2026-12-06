import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/error/app_exception.dart';
import '../../../core/farmer_app_controller.dart';
import '../../../core/theme.dart';
import '../models/nominee.dart';

/// Farmer self-service nominee management — mirrors web FarmerNomineesView.
class NomineesScreen extends StatefulWidget {
  const NomineesScreen({super.key});

  @override
  State<NomineesScreen> createState() => _NomineesScreenState();
}

class _NomineesScreenState extends State<NomineesScreen> {
  List<Nominee> _nominees = [];
  bool _isLoading = true;
  bool _isSaving = false;
  String? _message;
  String? _editingId;

  final _nameCtrl = TextEditingController();
  final _nrcCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _relationshipCtrl = TextEditingController();
  final _notesCtrl = TextEditingController();
  bool _canDeliver = true;
  bool _canReceivePayment = false;

  FarmerAppController get _ctrl => context.read<FarmerAppController>();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _nrcCtrl.dispose();
    _phoneCtrl.dispose();
    _relationshipCtrl.dispose();
    _notesCtrl.dispose();
    super.dispose();
  }

  void _resetForm() {
    _editingId = null;
    _nameCtrl.clear();
    _nrcCtrl.clear();
    _phoneCtrl.clear();
    _relationshipCtrl.clear();
    _notesCtrl.clear();
    setState(() {
      _canDeliver = true;
      _canReceivePayment = false;
    });
  }

  void _editNominee(Nominee n) {
    _editingId = n.id;
    _nameCtrl.text = n.fullName;
    _nrcCtrl.text = n.nrcNumber;
    _phoneCtrl.text = n.phoneNumber;
    _relationshipCtrl.text = n.relationship ?? '';
    _notesCtrl.text = n.notes ?? '';
    setState(() {
      _canDeliver = n.canDeliverCrop;
      _canReceivePayment = n.canReceivePayment;
    });
  }

  Future<void> _load() async {
    setState(() => _isLoading = true);
    try {
      final raw = await _ctrl.listNominees();
      _nominees = raw.map(Nominee.fromJson).toList();
      _message = null;
    } catch (e) {
      _message = ErrorHandler.mapException(e).message;
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _save() async {
    if (!_canDeliver && !_canReceivePayment) {
      setState(() => _message = 'Choose at least one permission.');
      return;
    }
    setState(() => _isSaving = true);
    try {
      final body = {
        'full_name': _nameCtrl.text.trim(),
        'nrc_number': _nrcCtrl.text.trim(),
        'phone_number': _phoneCtrl.text.trim(),
        'relationship': _relationshipCtrl.text.trim(),
        'notes': _notesCtrl.text.trim(),
        'can_deliver_crop': _canDeliver,
        'can_receive_payment': _canReceivePayment,
      };
      final result = await (_editingId == null
          ? _ctrl.createNominee(body)
          : _ctrl.updateNominee(_editingId!, body));
      final pwd = result?['temporary_password']?.toString();
      setState(() {
        _message = pwd != null
            ? 'Nominee added. Temporary password: $pwd'
            : 'Nominee saved.';
      });
      _resetForm();
      await _load();
    } catch (e) {
      setState(() => _message = ErrorHandler.mapException(e).message);
    } finally {
      if (mounted) setState(() => _isSaving = false);
    }
  }

  Future<void> _authorize(Nominee n) async {
    try {
      await _ctrl.authorizeNominee(n.id);
      setState(() => _message = 'Nominee authorized.');
      await _load();
    } catch (e) {
      setState(() => _message = ErrorHandler.mapException(e).message);
    }
  }

  Future<void> _activate(Nominee n) async {
    try {
      await _ctrl.activateNominee(n.id);
      setState(() => _message = 'Nominee activated.');
      await _load();
    } catch (e) {
      setState(() => _message = ErrorHandler.mapException(e).message);
    }
  }

  Future<void> _revoke(Nominee n) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Revoke nominee?'),
        content: Text('Revoke ${n.fullName} from your team?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Revoke')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await _ctrl.revokeNominee(n.id);
      setState(() => _message = 'Nominee revoked.');
      await _load();
    } catch (e) {
      setState(() => _message = ErrorHandler.mapException(e).message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final slotCount = _nominees.length;

    return Scaffold(
      backgroundColor: AgroColors.background,
      appBar: AppBar(
        backgroundColor: AgroColors.appBarGreen,
        title: const Text('Nominee Team', style: TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_rounded, color: Colors.white),
          onPressed: () => Navigator.of(context).pop(),
        ),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 100),
          children: [
            if (_message != null)
              Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 12),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AgroColors.primaryLight,
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Text(_message!, style: const TextStyle(color: AgroColors.primary, fontWeight: FontWeight.w600)),
              ),

            _SlotCard(count: slotCount, onAdd: _resetForm, canAdd: slotCount < 2),
            const SizedBox(height: 12),

            _FormCard(
              isEditing: _editingId != null,
              nameCtrl: _nameCtrl,
              nrcCtrl: _nrcCtrl,
              phoneCtrl: _phoneCtrl,
              relationshipCtrl: _relationshipCtrl,
              notesCtrl: _notesCtrl,
              canDeliver: _canDeliver,
              canReceivePayment: _canReceivePayment,
              onCanDeliverChanged: (v) => setState(() => _canDeliver = v),
              onCanReceiveChanged: (v) => setState(() => _canReceivePayment = v),
              onSave: _save,
              onClear: _resetForm,
              isSaving: _isSaving,
            ),
            const SizedBox(height: 12),

            if (_isLoading)
              const Center(child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator())),

            ..._nominees.map((n) => _NomineeCard(
                  nominee: n,
                  onEdit: () => _editNominee(n),
                  onAuthorize: n.farmerAuthorizedAt == null ? () => _authorize(n) : null,
                  onActivate: (n.consentStatus == 'ready' && n.status != 'ACTIVE') ? () => _activate(n) : null,
                  onRevoke: () => _revoke(n),
                ),),

            if (!_isLoading && _nominees.isEmpty)
              Container(
                padding: const EdgeInsets.all(24),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: AgroColors.cardBorder),
                ),
                child: const Column(
                  children: [
                    Icon(Icons.group_add_outlined, size: 48, color: AgroColors.textSecondary),
                    SizedBox(height: 12),
                    Text('No nominees yet', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: AgroColors.textPrimary)),
                    SizedBox(height: 6),
                    Text('Add up to two trusted people to deliver produce to buyers, collect payments, or both.', textAlign: TextAlign.center, style: TextStyle(color: AgroColors.textSecondary)),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

// ── Slot counter card ─────────────────────────────────────────────

class _SlotCard extends StatelessWidget {
  const _SlotCard({required this.count, required this.onAdd, required this.canAdd});
  final int count;
  final VoidCallback onAdd;
  final bool canAdd;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Team slots', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: AgroColors.textSecondary, letterSpacing: 0.5)),
                const SizedBox(height: 4),
                Text('$count/2 nominees', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: AgroColors.textPrimary)),
              ],
            ),
            FilledButton.icon(
              onPressed: canAdd ? onAdd : null,
              icon: const Icon(Icons.add, size: 18),
              label: const Text('Add'),
            ),
          ],
        ),
      );
}

// ── Add / Edit form card ──────────────────────────────────────────

class _FormCard extends StatelessWidget {
  const _FormCard({
    required this.isEditing,
    required this.nameCtrl,
    required this.nrcCtrl,
    required this.phoneCtrl,
    required this.relationshipCtrl,
    required this.notesCtrl,
    required this.canDeliver,
    required this.canReceivePayment,
    required this.onCanDeliverChanged,
    required this.onCanReceiveChanged,
    required this.onSave,
    required this.onClear,
    required this.isSaving,
  });

  final bool isEditing;
  final TextEditingController nameCtrl;
  final TextEditingController nrcCtrl;
  final TextEditingController phoneCtrl;
  final TextEditingController relationshipCtrl;
  final TextEditingController notesCtrl;
  final bool canDeliver;
  final bool canReceivePayment;
  final ValueChanged<bool> onCanDeliverChanged;
  final ValueChanged<bool> onCanReceiveChanged;
  final VoidCallback onSave;
  final VoidCallback onClear;
  final bool isSaving;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(isEditing ? 'Edit nominee' : 'Add nominee',
                style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: AgroColors.textPrimary),),
            const SizedBox(height: 14),
            _field('Full name', nameCtrl, required: true),
            const SizedBox(height: 12),
            _field('NRC', nrcCtrl, required: true),
            const SizedBox(height: 12),
            _field('Phone number', phoneCtrl, required: true, keyboardType: TextInputType.phone),
            const SizedBox(height: 12),
            _field('Relationship', relationshipCtrl, hint: 'Spouse, child, sibling'),
            const SizedBox(height: 14),
            const Text('Permissions', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: AgroColors.textSecondary)),
            const SizedBox(height: 8),
            _CheckRow(label: 'Deliver produce', value: canDeliver, onChanged: onCanDeliverChanged),
            _CheckRow(label: 'Collect payments', value: canReceivePayment, onChanged: onCanReceiveChanged),
            const SizedBox(height: 12),
            _field('Notes', notesCtrl, maxLines: 3),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: FilledButton(
                    onPressed: isSaving ? null : onSave,
                    child: Text(isSaving ? 'Saving...' : 'Save'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: OutlinedButton(
                    onPressed: onClear,
                    child: const Text('Clear'),
                  ),
                ),
              ],
            ),
          ],
        ),
      );

  Widget _field(String label, TextEditingController ctrl, {bool required = false, String? hint, int maxLines = 1, TextInputType? keyboardType}) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text.rich(
            TextSpan(
              text: label,
              children: required ? [const TextSpan(text: ' *', style: TextStyle(color: AgroColors.error))] : null,
            ),
            style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: AgroColors.textSecondary),
          ),
          const SizedBox(height: 6),
          TextFormField(
            controller: ctrl,
            maxLines: maxLines,
            keyboardType: keyboardType,
            decoration: InputDecoration(
              hintText: hint,
              isDense: true,
              contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(10), borderSide: const BorderSide(color: AgroColors.cardBorder)),
              enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(10), borderSide: const BorderSide(color: AgroColors.cardBorder)),
            ),
          ),
        ],
      );
}

class _CheckRow extends StatelessWidget {
  const _CheckRow({required this.label, required this.value, required this.onChanged});
  final String label;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        visualDensity: VisualDensity.compact,
        title: Text(label, style: const TextStyle(fontSize: 14)),
        value: value,
        onChanged: (v) => onChanged(v ?? false),
        controlAffinity: ListTileControlAffinity.leading,
      );
}

// ── Nominee card ──────────────────────────────────────────────────

class _NomineeCard extends StatelessWidget {
  const _NomineeCard({
    required this.nominee,
    required this.onEdit,
    this.onAuthorize,
    this.onActivate,
    required this.onRevoke,
  });

  final Nominee nominee;
  final VoidCallback onEdit;
  final VoidCallback? onAuthorize;
  final VoidCallback? onActivate;
  final VoidCallback onRevoke;

  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(nominee.consentStatus.toUpperCase(), style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: AgroColors.textSecondary, letterSpacing: 0.5)),
                      const SizedBox(height: 4),
                      Text(nominee.fullName, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: AgroColors.textPrimary)),
                      Text('${nominee.phoneNumber} · ${nominee.nrcNumber}', style: const TextStyle(color: AgroColors.textSecondary, fontSize: 13)),
                    ],
                  ),
                ),
                StatusPill(label: nominee.status),
              ],
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                if (nominee.canDeliverCrop) _chip('Deliver produce'),
                if (nominee.canReceivePayment) _chip('Collect payments'),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                _consentDot(nominee.farmerAuthorizedAt != null, 'Farmer authorized'),
                const SizedBox(width: 14),
                _consentDot(nominee.nomineeTermsAcceptedAt != null, 'Terms witnessed'),
              ],
            ),
            if (nominee.temporaryPassword != null && nominee.temporaryPassword!.isNotEmpty) ...[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: AgroColors.goldenLight,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text.rich(
                  TextSpan(
                    text: 'Temporary password: ',
                    style: const TextStyle(fontSize: 13, color: AgroColors.golden),
                    children: [TextSpan(text: nominee.temporaryPassword, style: const TextStyle(fontWeight: FontWeight.w800))],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _ActionButton(label: 'Edit', onTap: onEdit),
                if (onAuthorize != null) _ActionButton(label: 'Authorize', onTap: onAuthorize!),
                if (onActivate != null) _ActionButton(label: 'Activate', onTap: onActivate!, primary: true),
                _ActionButton(label: 'Revoke', onTap: onRevoke, destructive: true),
              ],
            ),
          ],
        ),
      );

  Widget _chip(String label) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          color: AgroColors.primaryLight,
          borderRadius: BorderRadius.circular(999),
        ),
        child: Text(label, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: AgroColors.primary)),
      );

  Widget _consentDot(bool done, String label) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 10,
            height: 10,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: done ? AgroColors.success : AgroColors.cardBorder,
            ),
          ),
          const SizedBox(width: 6),
          Text(label, style: TextStyle(fontSize: 12, color: done ? AgroColors.success : AgroColors.textSecondary, fontWeight: FontWeight.w600)),
        ],
      );
}

class _ActionButton extends StatelessWidget {
  const _ActionButton({required this.label, required this.onTap, this.primary = false, this.destructive = false});

  final String label;
  final VoidCallback onTap;
  final bool primary;
  final bool destructive;

  @override
  Widget build(BuildContext context) {
    Color bg;
    Color fg;
    if (destructive) {
      bg = AgroColors.error.withValues(alpha: 0.08);
      fg = AgroColors.error;
    } else if (primary) {
      bg = AgroColors.primary;
      fg = Colors.white;
    } else {
      bg = AgroColors.background;
      fg = AgroColors.textSecondary;
    }
    return ElevatedButton(
      onPressed: onTap,
      style: ElevatedButton.styleFrom(
        backgroundColor: bg,
        foregroundColor: fg,
        elevation: 0,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        textStyle: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
      ),
      child: Text(label),
    );
  }
}
