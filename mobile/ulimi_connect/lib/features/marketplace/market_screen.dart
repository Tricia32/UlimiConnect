import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/farmer_app_controller.dart';
import '../../core/theme.dart';
import '../deliveries/delivery_map.dart';
import 'market_forms.dart';

enum Board { farmer, buyer, driver }

class MarketScreen extends StatefulWidget {
  const MarketScreen({
    super.key,
    required this.board,
    this.offers = false,
    this.listing,
  });
  final Board board;
  final bool offers;
  final String? listing;
  @override
  State<MarketScreen> createState() => _MarketScreenState();
}

class _MarketScreenState extends State<MarketScreen> {
  final crop = TextEditingController(), district = TextEditingController();
  final province = TextEditingController(),
      low = TextEditingController(),
      high = TextEditingController();
  String filterUnit = '';
  Map<String, String> filters = {};
  List<Data> rows = [];
  String? error, cursor;
  bool busy = false;
  bool get buyer => widget.board == Board.buyer;
  bool get driver => widget.board == Board.driver;
  bool get offers => widget.offers;
  String get title => offers
      ? (buyer ? 'My offers' : 'Buyer offers')
      : driver
          ? 'Available loads'
          : buyer
              ? 'Find produce'
              : 'My produce';
  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    crop.dispose();
    district.dispose();
    province.dispose();
    low.dispose();
    high.dispose();
    super.dispose();
  }

  Future<void> load({bool more = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    final path = offers
        ? 'inquiries'
        : driver
            ? 'loads'
            : buyer
                ? 'listings'
                : 'listings/mine';
    try {
      if (buyer && !offers && !more) {
        filters = {
          'q': crop.text.trim(),
          'district': district.text.trim(),
          'province': province.text.trim(),
          'unit': filterUnit,
          'min_price': low.text.trim(),
          'max_price': high.text.trim(),
        }..removeWhere((key, value) => value.isEmpty);
      }
      final res = await context.read<FarmerAppController>().api.get(
        '$marketPath$path/',
        queryParams: {
          if (more && cursor != null) 'cursor': cursor!,
          if (widget.listing != null) 'listing': widget.listing!,
          ...filters,
        },
      );
      if (!mounted) return;
      if (!res.ok) {
        if (!more) {
          rows = [];
          cursor = null;
        }
        error = failure(res);
        return;
      }
      final items = (res.map['results'] as List? ?? res.list).whereType<Data>();
      rows = [if (more) ...rows, ...items];
      final next = res.map['next'];
      cursor = next == null
          ? null
          : Uri.parse(next.toString()).queryParameters['cursor'];
      if (offers && !buyer) rows.sort(compareOffers);
    } on Exception {
      error = 'Cannot load $title. Check your connection and retry.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> edit(Task task, [Data row = const {}]) async {
    final changed = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => MarketForm(task, row: row)),
    );
    if (!mounted || changed != true) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          switch (task) {
            Task.offer => 'Offer sent. Follow it in My offers.',
            Task.sell => 'Listing published.',
            Task.quote => 'Quote submitted.',
            Task.report => 'Report submitted.',
            Task.rate => 'Thank you for your rating.',
            _ => 'Changes saved.'
          },
        ),
      ),
    );
    await load();
  }

  Future<void> showOffers([String? listing]) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => MarketScreen(
          board: widget.board,
          offers: true,
          listing: listing,
        ),
      ),
    );
    if (mounted) await load();
  }

  Future<void> act(
    String path,
    String action,
    String details, [
    Data body = const {},
  ]) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(action),
        content: Text(details),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Go back'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(action),
          ),
        ],
      ),
    );
    if (yes != true || !mounted || busy) return;
    setState(() => busy = true);
    try {
      final res = await context
          .read<FarmerAppController>()
          .api
          .post('$marketPath$path/', body: body);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(res.ok ? 'Saved.' : failure(res))),
      );
    } on Exception {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Connection lost. Refresh before trying again.'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (mounted) await load();
  }

  Widget panel(String heading, String detail, List<Widget> children) =>
      Container(
        margin: const EdgeInsets.only(bottom: 14),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              heading,
              style: const TextStyle(
                fontWeight: FontWeight.w800,
                fontSize: 20,
                color: AgroColors.primaryDark,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              detail,
              style: const TextStyle(
                height: 1.45,
                color: AgroColors.textSecondary,
              ),
            ),
            const SizedBox(height: 10),
            ...children,
          ],
        ),
      );
  Widget map(Data row) => ExpansionTile(
        tilePadding: EdgeInsets.zero,
        title: const Text('View pickup on map'),
        children: [
          SizedBox(height: 230, child: DeliveryMap(pickup: meeting(row))),
        ],
      );

  Widget listingCard(Data item) {
    final path = "listings/${item['id']}";
    final seller = item['seller'];
    final active = item['status'] == 'ACTIVE' &&
        DateTime.parse(item['expires_at'].toString()).isAfter(DateTime.now());
    return panel(
        "${item['produce_name']}   K${item['price_zmw']} / ${item['unit_display']}",
        "${item['quantity']} ${item['unit_display']}   •   Ready ${item['available_from']}\n${item['location_note']}, ${item['district_text']}\n${item['reference_code']}   •   ${active ? item['status_display'] : item['status'] == 'ACTIVE' ? 'Expired' : item['status_display']}",
        [
          if (item['description'] != '') Text(item['description'].toString()),
          if (meeting(item) != null) map(item),
          if (buyer) ...[
            Text(
              "${seller['name']}   ${seller['is_verified'] == true ? 'Verified farmer' : ''}   ${seller['rating_average'] ?? 'No ratings yet'}",
            ),
            const SizedBox(height: 10),
            FilledButton(
              onPressed: () => edit(Task.offer, item),
              child: const Text('Make an offer'),
            ),
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              children: [
                TextButton(
                  onPressed: () => act(
                    '$path/inquire',
                    'Exchange numbers',
                    'Your phone number will be shared with the farmer. Check My offers for their contact details.',
                  ),
                  child: const Text('Contact farmer'),
                ),
                TextButton(
                  onPressed: () => edit(Task.report, item),
                  child: const Text('Report'),
                ),
              ],
            ),
          ] else ...[
            FilledButton.tonal(
              onPressed: () => showOffers(item['id'].toString()),
              child: Text("View enquiries (${item['inquiry_count']})"),
            ),
            if (active)
              Wrap(
                alignment: WrapAlignment.spaceBetween,
                children: [
                  TextButton(
                    onPressed: () => edit(Task.edit, item),
                    child: const Text('Edit'),
                  ),
                  TextButton(
                    onPressed: () => act(
                      '$path/mark-sold',
                      'Mark sold',
                      'Only use this for sales made outside the app. This will close the listing.',
                    ),
                    child: const Text('Mark sold'),
                  ),
                  TextButton(
                    onPressed: () => act(
                      '$path/withdraw',
                      'Withdraw',
                      'Close this listing and stop receiving offers?',
                    ),
                    child: const Text('Withdraw'),
                  ),
                ],
              ),
          ],
        ]);
  }

  Widget loadCard(Data item) => panel(
          "${item['produce']}   •   ${item['quantity']} ${item['unit']}",
          "${item['pickup']}, ${item['district']} → ${item['destination']}\nCollect on ${item['pickup_date']}",
          [
            if (meeting(item) != null) map(item),
            if (item['fee'] == null)
              FilledButton(
                onPressed: () => edit(Task.quote, item),
                child: const Text('Quote for this trip'),
              )
            else
              Text(
                "Your quote   K${item['fee']}",
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
          ]);

  Widget offerCard(Data item) {
    final path = "inquiries/${item['id']}";
    final contact = item[buyer ? 'farmer_contact' : 'buyer_contact'];
    final String? phone = contact['phone_number'] as String?;
    final Data? terms = item['terms'] as Data?;
    final accepted = item['accepted_at'] != null;
    final received = item['received_at'] != null;
    final open = item['status'] == 'OPEN' || item['status'] == 'RESPONDED';
    final options = (terms?['options'] as List? ?? []).whereType<Data>();
    final delivery = terms?['delivery'];
    final status = !open
        ? item['status_display']
        : received
            ? 'Buyer received produce'
            : accepted
                ? 'Collection agreed'
                : terms != null && terms['open'] != true
                    ? 'Unavailable'
                    : item['status_display'];
    return panel(
        "${item['listing_produce']}   •   ${contact['name']}",
        "${item['listing_reference']}   •   $status${buyer ? '' : '\n${kinds[contact['buyer_type']] ?? 'Buyer'}'}",
        [
          if (item['message'] != '') Text(item['message'].toString()),
          if (terms != null) ...[
            Text(
              "${item['quantity_wanted']} ${terms['unit']} at K${item['offer_price']} each\nTotal K${terms['gross']}   •   ${item['pickup_date']}",
            ),
            if (item['destination'] != '')
              Text("Delivery to ${item['destination']}"),
            if (delivery != null)
              Text(
                "Trip status   ${delivery.toString().replaceAll('_', ' ').toLowerCase()}",
              ),
            if (options.isEmpty && open) const Text('Awaiting driver quotes.'),
            for (final option in options)
              Container(
                margin: const EdgeInsets.only(top: 10),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AgroColors.primaryLight,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      "${option['driver']}   •   Transport K${option['fee']}",
                    ),
                    Text(
                      "${buyer ? 'Farmer keeps' : 'You keep'} K${option['net']}",
                      style: const TextStyle(
                        fontSize: 20,
                        fontWeight: FontWeight.w800,
                        color: AgroColors.primaryDark,
                      ),
                    ),
                    if (!buyer && terms['open'] == true)
                      FilledButton(
                        onPressed: () => act(
                          '$path/accept',
                          'Accept offer',
                          "${option['driver']} on ${item['pickup_date']}. You keep K${option['net']} after transport. This reserves the entire lot and declines other offers.",
                          {'quote': option['id']},
                        ),
                        child: const Text('Accept offer'),
                      ),
                  ],
                ),
              ),
            if (open &&
                accepted &&
                buyer &&
                !received &&
                (delivery == null || delivery == 'DELIVERED'))
              FilledButton(
                onPressed: () => act(
                  '$path/receive',
                  'Confirm receipt',
                  'Confirm you received the produce.',
                ),
                child: const Text('Confirm receipt'),
              ),
          ],
          if (!buyer && terms == null && item['status'] == 'OPEN')
            OutlinedButton(
              onPressed: () => act(
                '$path/respond',
                'Mark as answered',
                'Have you contacted this buyer?',
              ),
              child: const Text('Mark as answered'),
            ),
          if (open && !buyer && (received || terms == null))
            FilledButton(
              onPressed: () => act(
                '$path/complete',
                'Confirm sale',
                'Confirm that the deal is complete and close this listing.',
                {'mark_listing_sold': true},
              ),
              child: const Text('Confirm sale'),
            ),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            children: [
              if (phone != null && phone != '')
                TextButton.icon(
                  icon: const Icon(Icons.call_outlined),
                  label: Text(phone),
                  onPressed: () async {
                    final ok = await launchUrl(Uri(scheme: 'tel', path: phone));
                    if (!ok && mounted) {
                      ScaffoldMessenger.of(context)
                          .showSnackBar(SnackBar(content: Text('Call $phone')));
                    }
                  },
                ),
              if (open &&
                  !received &&
                  (!accepted || delivery == null || delivery == 'CANCELLED'))
                TextButton(
                  onPressed: () => act(
                    "$path/${buyer ? 'cancel' : 'decline'}",
                    buyer ? 'Cancel offer' : 'Decline',
                    'Close this enquiry?',
                  ),
                  child: Text(buyer ? 'Cancel' : 'Decline'),
                ),
              if (item['can_rate'] == true)
                TextButton(
                  onPressed: () => edit(Task.rate, item),
                  child: const Text('Rate sale'),
                ),
            ],
          ),
        ]);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: AgroColors.background,
        appBar: AppBar(
          title: Text(title),
          actions: [
            IconButton(
              onPressed: busy ? null : load,
              tooltip: 'Refresh',
              icon: const Icon(Icons.refresh),
            ),
            if (buyer && !offers)
              IconButton(
                onPressed: () => context.read<FarmerAppController>().signOut(),
                tooltip: 'Sign out',
                icon: const Icon(Icons.logout),
              ),
          ],
        ),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: load,
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.all(16),
              children: [
                if (!offers && !driver) ...[
                  if (buyer) ...[
                    TextField(
                      controller: crop,
                      decoration: const InputDecoration(
                        labelText: 'Crop or listing code',
                        prefixIcon: Icon(Icons.search),
                      ),
                      onSubmitted: (_) => load(),
                    ),
                    TextField(
                      controller: district,
                      decoration: const InputDecoration(
                        labelText: 'District (optional)',
                        prefixIcon: Icon(Icons.location_on_outlined),
                      ),
                      onSubmitted: (_) => load(),
                    ),
                    ExpansionTile(
                      tilePadding: EdgeInsets.zero,
                      title: const Text('Province, unit and price'),
                      children: [
                        TextField(
                          controller: province,
                          decoration: const InputDecoration(
                            labelText: 'Province',
                          ),
                        ),
                        DropdownButtonFormField<String>(
                          initialValue: filterUnit,
                          decoration: const InputDecoration(labelText: 'Unit'),
                          items: [
                            const DropdownMenuItem(
                              value: '',
                              child: Text('Any unit'),
                            ),
                            for (final e in units.entries)
                              DropdownMenuItem(
                                value: e.key,
                                child: Text(e.value),
                              ),
                          ],
                          onChanged: (v) =>
                              setState(() => filterUnit = v ?? ''),
                        ),
                        Row(
                          children: [
                            for (final field in [
                              (low, 'Min K'),
                              (high, 'Max K'),
                            ])
                              Expanded(
                                child: TextField(
                                  controller: field.$1,
                                  decoration: InputDecoration(
                                    labelText: field.$2,
                                  ),
                                  keyboardType:
                                      const TextInputType.numberWithOptions(
                                          decimal: true),
                                ),
                              ),
                          ],
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                  ],
                  Wrap(
                    spacing: 10,
                    children: [
                      FilledButton.icon(
                        onPressed: buyer ? () => load() : () => edit(Task.sell),
                        icon: Icon(buyer ? Icons.search : Icons.add),
                        label: Text(buyer ? 'Search' : 'Sell produce'),
                      ),
                      OutlinedButton(
                        onPressed: () => showOffers(),
                        child: Text(buyer ? 'My offers' : 'Buyer offers'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                ],
                if (busy) const LinearProgressIndicator(),
                if (error != null)
                  TextButton(onPressed: load, child: Text('$error Retry')),
                if (!busy && error == null && rows.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 56),
                    child: Column(
                      children: [
                        Icon(
                          driver
                              ? Icons.local_shipping_outlined
                              : Icons.storefront_outlined,
                          size: 46,
                          color: AgroColors.primary,
                        ),
                        const SizedBox(height: 14),
                        Text(
                          offers
                              ? 'No enquiries or offers yet.'
                              : driver
                                  ? 'No loads awaiting quotes.'
                                  : buyer
                                      ? 'No listings found. Try another crop or district.'
                                      : 'List a crop and the date it will be ready.',
                          textAlign: TextAlign.center,
                        ),
                      ],
                    ),
                  ),
                for (final row in rows)
                  offers
                      ? offerCard(row)
                      : driver
                          ? loadCard(row)
                          : listingCard(row),
                if (cursor != null)
                  OutlinedButton(
                    onPressed: busy ? null : () => load(more: true),
                    child: const Text('Load more'),
                  ),
              ],
            ),
          ),
        ),
      );
}

int compareOffers(Data a, Data b) {
  final lot = a['listing_reference']
      .toString()
      .compareTo(b['listing_reference'].toString());
  if (lot != 0) return lot;
  double net(Data row) {
    final choices = row['terms']?['options'] as List?;
    if (choices == null || choices.isEmpty || row['terms']['open'] != true) {
      return double.negativeInfinity;
    }
    return double.parse(choices.first['net'].toString());
  }

  return net(b).compareTo(net(a));
}
