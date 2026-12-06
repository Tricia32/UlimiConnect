import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/farmer_app_controller.dart';
import '../../../core/theme.dart';

/// Cooperative members screen.
///
/// Fetches cooperative info, member stats, and member list from the API.
/// Shows search, filter tabs, and member cards with initials/NRC/status.
class CooperativeScreen extends StatefulWidget {
  const CooperativeScreen({super.key});

  @override
  State<CooperativeScreen> createState() => _CooperativeScreenState();
}

class _CooperativeScreenState extends State<CooperativeScreen> {
  String _filter = 'ALL';
  String _searchQuery = '';
  bool _loading = true;
  String? _error;
  Map<String, dynamic>? _data;

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    final ctrl = context.read<FarmerAppController>();
    final result = await ctrl.fetchCooperativeData();

    if (!mounted) return;

    if (result == null) {
      setState(() {
        _loading = false;
        _error = 'Could not load cooperative data. Pull down to retry.';
      });
    } else {
      setState(() {
        _loading = false;
        _data = result;
      });
    }
  }

  List<Map<String, dynamic>> get _filteredMembers {
    final members = (_data?['members'] as List?)
            ?.whereType<Map<String, dynamic>>()
            .map(Map<String, dynamic>.from)
            .toList() ??
        [];

    var filtered = members;

    // Apply verification filter
    if (_filter == 'VERIFIED') {
      filtered = filtered
          .where((m) =>
              (m['verificationStatus']?.toString().toUpperCase() ?? '') ==
              'VERIFIED',)
          .toList();
    } else if (_filter == 'PENDING') {
      filtered = filtered
          .where((m) =>
              (m['verificationStatus']?.toString().toUpperCase() ?? '') !=
              'VERIFIED',)
          .toList();
    }

    // Apply search
    if (_searchQuery.isNotEmpty) {
      final q = _searchQuery.toLowerCase();
      filtered = filtered
          .where((m) =>
              (m['name']?.toString().toLowerCase() ?? '').contains(q) ||
              (m['nrc']?.toString().toLowerCase() ?? '').contains(q),)
          .toList();
    }

    return filtered;
  }

  @override
  Widget build(BuildContext context) {
    final coop = _data?['cooperative'] as Map<String, dynamic>?;
    final stats = _data?['stats'] as Map<String, dynamic>?;
    final coopName = coop?['name']?.toString() ?? 'Cooperative';
    final regNumber = coop?['registrationNumber']?.toString() ?? '';
    final leaderName = coop?['leaderName']?.toString() ?? '';
    final total = stats?['total']?.toString() ?? '0';
    final verified = stats?['verified']?.toString() ?? '0';
    final pending = stats?['pending']?.toString() ?? '0';

    return Scaffold(
      appBar: agroAppBar(
        context,
        coopName.length > 28 ? '${coopName.substring(0, 28)}...' : coopName,
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? _buildError()
              : _data == null
                  ? _buildEmpty()
                  : RefreshIndicator(
                      onRefresh: _loadData,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          // Registration header
                          Container(
                            width: double.infinity,
                            padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                            color: AgroColors.background,
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${regNumber.isNotEmpty ? 'Registration #$regNumber · ' : ''}${leaderName.isNotEmpty ? '$leaderName (Leader)' : ''}',
                                  style: const TextStyle(
                                    fontSize: 13,
                                    color: AgroColors.textSecondary,
                                  ),
                                ),
                                const SizedBox(height: 10),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 6,
                                  children: [
                                    _StatChip(
                                        label: '$total Members',
                                        color: AgroColors.primary,),
                                    _StatChip(
                                        label: '$verified Verified',
                                        color: AgroColors.success,),
                                    _StatChip(
                                        label: '$pending Pending',
                                        color: AgroColors.warning,),
                                  ],
                                ),
                              ],
                            ),
                          ),

                          // Search
                          Padding(
                            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                            child: TextField(
                              onChanged: (v) =>
                                  setState(() => _searchQuery = v),
                              decoration: InputDecoration(
                                hintText: 'Search member...',
                                prefixIcon:
                                    const Icon(Icons.search, size: 20),
                                isDense: true,
                                contentPadding: const EdgeInsets.symmetric(
                                    horizontal: 12, vertical: 10,),
                                border: OutlineInputBorder(
                                  borderRadius: BorderRadius.circular(12),
                                  borderSide: const BorderSide(
                                      color: AgroColors.cardBorder,),
                                ),
                                enabledBorder: OutlineInputBorder(
                                  borderRadius: BorderRadius.circular(12),
                                  borderSide: const BorderSide(
                                      color: AgroColors.cardBorder,),
                                ),
                              ),
                            ),
                          ),

                          // Filter tabs
                          Padding(
                            padding:
                                const EdgeInsets.symmetric(horizontal: 16),
                            child: SingleChildScrollView(
                              scrollDirection: Axis.horizontal,
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children:
                                    ['ALL', 'VERIFIED', 'PENDING'].map((f) {
                                  final selected = _filter == f;
                                  return Padding(
                                    padding: const EdgeInsets.only(right: 8),
                                    child: ChoiceChip(
                                      label: Text(
                                        f,
                                        style: TextStyle(
                                          fontSize: 11,
                                          fontWeight: FontWeight.w700,
                                          color: selected
                                              ? Colors.white
                                              : AgroColors.textPrimary,
                                        ),
                                      ),
                                      selected: selected,
                                      selectedColor: AgroColors.primary,
                                      backgroundColor: Colors.white,
                                      side: BorderSide(
                                        color: selected
                                            ? AgroColors.primary
                                            : AgroColors.cardBorder,
                                      ),
                                      onSelected: (_) =>
                                          setState(() => _filter = f),
                                      visualDensity: VisualDensity.compact,
                                    ),
                                  );
                                }).toList(),
                              ),
                            ),
                          ),

                          const SizedBox(height: 8),

                          // Member list
                          Expanded(
                            child: _filteredMembers.isEmpty
                                ? Center(
                                    child: Text(
                                      _searchQuery.isNotEmpty
                                          ? 'No members match "$_searchQuery"'
                                          : 'No members found',
                                      style: const TextStyle(
                                          color: AgroColors.textSecondary,),
                                    ),
                                  )
                                : ListView.separated(
                                    padding: const EdgeInsets.fromLTRB(
                                        16, 0, 16, 100,),
                                    itemCount: _filteredMembers.length,
                                    separatorBuilder: (_, __) =>
                                        const Divider(height: 1),
                                    itemBuilder: (_, i) =>
                                        _MemberTile(member: _filteredMembers[i]),
                                  ),
                          ),
                        ],
                      ),
                    ),
    );
  }

  Widget _buildError() => Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.error_outline,
                size: 48, color: AgroColors.textSecondary,),
            const SizedBox(height: 16),
            Text(
              _error!,
              textAlign: TextAlign.center,
              style: const TextStyle(color: AgroColors.textSecondary),
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: _loadData,
              icon: const Icon(Icons.refresh),
              label: const Text('Retry'),
            ),
          ],
        ),
      ),
    );

  Widget _buildEmpty() => const Center(
      child: Padding(
        padding: EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.groups_outlined,
                size: 48, color: AgroColors.textSecondary,),
            SizedBox(height: 16),
            Text(
              'No cooperative found',
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w600,
                color: AgroColors.textSecondary,
              ),
            ),
            SizedBox(height: 8),
            Text(
              'You are not currently assigned to a cooperative.',
              textAlign: TextAlign.center,
              style: TextStyle(color: AgroColors.textSecondary),
            ),
          ],
        ),
      ),
    );
}

class _StatChip extends StatelessWidget {
  const _StatChip({required this.label, required this.color});

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) => Text(
      label,
      style: TextStyle(
        fontSize: 13,
        fontWeight: FontWeight.w700,
        color: color,
      ),
    );
}

class _MemberTile extends StatelessWidget {
  const _MemberTile({required this.member});

  final Map<String, dynamic> member;

  @override
  Widget build(BuildContext context) {
    final name = member['name']?.toString() ?? 'Unknown';
    final nrc = member['nrc']?.toString() ?? '';
    final initials = member['initials']?.toString() ??
        name
            .split(' ')
            .where((w) => w.isNotEmpty)
            .take(2)
            .map((w) => w[0].toUpperCase())
            .join();
    final status = member['verificationStatus']?.toString().toUpperCase() ?? 'PENDING';
    final primaryCrop = member['primaryCrop']?.toString() ?? '';

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: Row(
        children: [
          CircleAvatar(
            radius: 22,
            backgroundColor: AgroColors.primaryLight,
            child: Text(
              initials,
              style: const TextStyle(
                fontWeight: FontWeight.w700,
                color: AgroColors.primary,
                fontSize: 14,
              ),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  name,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AgroColors.textPrimary,
                  ),
                ),
                if (nrc.isNotEmpty) ...[
                  const SizedBox(height: 2),
                  Text(
                    nrc,
                    style: const TextStyle(
                      fontSize: 12,
                      color: AgroColors.textSecondary,
                      fontFamily: 'monospace',
                    ),
                  ),
                ],
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    StatusPill(label: status),
                    if (primaryCrop.isNotEmpty)
                      StatusPill(label: primaryCrop),
                  ],
                ),
              ],
            ),
          ),
          const Icon(Icons.chevron_right, color: AgroColors.textSecondary),
        ],
      ),
    );
  }
}
