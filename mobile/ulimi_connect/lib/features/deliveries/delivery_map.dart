import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/theme.dart';

const _lusaka = LatLng(-15.405, 28.315);

// Read-only examples. No server identifiers or write actions.
const sampleTrips = [
  {
    'produce': 'Tomatoes',
    'quantity': 20,
    'unit': 'crates',
    'status': 'IN_TRANSIT',
    'pickup': 'Chongwe',
    'pickup_lat': -15.329,
    'pickup_lng': 28.682,
    'destination': 'Soweto Market',
    'destination_lat': -15.423,
    'destination_lng': 28.272,
  },
  {
    'produce': 'Maize',
    'quantity': 45,
    'unit': 'bags',
    'status': 'ASSIGNED',
    'pickup': 'Chisamba',
    'pickup_lat': -14.98,
    'pickup_lng': 28.38,
    'destination': 'Lusaka',
    'destination_lat': -15.414,
    'destination_lng': 28.282,
  },
  {
    'produce': 'Cabbages',
    'quantity': 150,
    'unit': 'kg',
    'status': 'DELIVERED',
    'pickup': 'Chilanga',
    'pickup_lat': -15.55,
    'pickup_lng': 28.28,
    'destination': 'Kamwala',
    'destination_lat': -15.436,
    'destination_lng': 28.291,
  },
];

LatLng? deliveryPoint(Map<String, dynamic> item, String key) {
  final lat = double.tryParse('${item['${key}_lat']}');
  final lng = double.tryParse('${item['${key}_lng']}');
  if (lat == null ||
      lng == null ||
      !lat.isFinite ||
      !lng.isFinite ||
      lat.abs() > 85 ||
      lng.abs() > 180) return null;
  return LatLng(lat, lng);
}

class DeliveryMap extends StatelessWidget {
  const DeliveryMap(
      {super.key,
      this.pickup,
      this.destination,
      this.onPin,
      this.road = const [],
      this.vehicle});
  final List<LatLng> road;
  final LatLng? vehicle;

  final LatLng? pickup;
  final LatLng? destination;
  final ValueChanged<LatLng>? onPin;

  Marker _marker(LatLng point, bool start) => Marker(
        point: point,
        width: 34,
        height: 34,
        child: Semantics(
          label: start ? 'Pickup' : 'Destination',
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: start ? AgroColors.primaryDark : const Color(0xffa75305),
              shape: BoxShape.circle,
              border: Border.all(color: Colors.white, width: 3),
              boxShadow: const [
                BoxShadow(blurRadius: 5, color: Colors.black38)
              ],
            ),
            child: Center(
                child: Text(start ? 'A' : 'B',
                    style: const TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w800,
                    ))),
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final points = [
      if (pickup != null) pickup!,
      if (destination != null) destination!,
      ...road,
      if (vehicle != null) vehicle!
    ];
    final both = points.length > 1 && points.any((p) => p != points.first);
    return Stack(fit: StackFit.expand, children: [
      FlutterMap(
        options: MapOptions(
          initialCenter: points.isEmpty ? _lusaka : points.first,
          initialZoom: points.isEmpty ? 10 : 14,
          initialCameraFit: both
              ? CameraFit.bounds(
                  bounds: LatLngBounds.fromPoints(points),
                  padding: const EdgeInsets.fromLTRB(38, 32, 38, 52),
                  maxZoom: 16,
                )
              : null,
          minZoom: 3,
          maxZoom: 19,
          interactionOptions: const InteractionOptions(
              flags: InteractiveFlag.all & ~InteractiveFlag.rotate),
          onTap: onPin == null ? null : (_, point) => onPin!(point),
        ),
        children: [
          TileLayer(
            urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
            userAgentPackageName: 'com.ulimiconnect.farmer',
            maxNativeZoom: 19,
            panBuffer: 0,
            tileBuilder: (context, tile, image) => image.loadError
                ? const ColoredBox(
                    color: AgroColors.background,
                    child: Center(child: Text('Map unavailable')))
                : tile,
          ),
          if (road.length > 1)
            PolylineLayer(polylines: [
              Polyline(
                points: road,
                color: AgroColors.primaryDark,
                strokeWidth: 5,
                borderColor: Colors.white,
                borderStrokeWidth: 1.5,
              ),
            ]),
          MarkerLayer(markers: [
            if (pickup != null) _marker(pickup!, true),
            if (destination != null) _marker(destination!, false),
            if (vehicle != null)
              Marker(
                  point: vehicle!,
                  width: 38,
                  height: 38,
                  child: const DecoratedBox(
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: AgroColors.info,
                        boxShadow: [
                          BoxShadow(blurRadius: 5, color: Colors.black38)
                        ],
                      ),
                      child: Icon(Icons.local_shipping,
                          color: Colors.white,
                          size: 23,
                          semanticLabel: 'Vehicle'))),
          ]),
        ],
      ),
      Positioned(
          right: 0,
          bottom: 0,
          child: Material(
            color: Colors.white,
            child: InkWell(
              onTap: () async {
                final url =
                    Uri.parse('https://www.openstreetmap.org/copyright');
                if (!await launchUrl(url) && context.mounted) {
                  ScaffoldMessenger.of(context)
                      .showSnackBar(SnackBar(content: Text(url.toString())));
                }
              },
              child: const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 7, vertical: 5),
                  child: Text('© OpenStreetMap contributors',
                      style: TextStyle(
                          fontSize: 11, color: AgroColors.primaryDark))),
            ),
          )),
    ]);
  }
}

class PinPicker extends StatefulWidget {
  const PinPicker({super.key, required this.pickup, this.initial});
  final bool pickup;
  final LatLng? initial;
  @override
  State<PinPicker> createState() => _PinPickerState();
}

class _PinPickerState extends State<PinPicker> {
  late LatLng? point = widget.initial;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(
            title: Text(widget.pickup ? 'Pin pickup' : 'Pin destination')),
        body: SafeArea(
            child: Column(children: [
          Expanded(
              child: DeliveryMap(
            pickup: widget.pickup ? point : null,
            destination: widget.pickup ? null : point,
            onPin: (value) => setState(() => point = value),
          )),
          Padding(
              padding: const EdgeInsets.all(16),
              child: Column(children: [
                Text(point == null
                    ? 'Tap the map to place a pin.'
                    : '${point!.latitude.toStringAsFixed(5)}, ${point!.longitude.toStringAsFixed(5)}'),
                const SizedBox(height: 10),
                SizedBox(
                    width: double.infinity,
                    child: FilledButton(
                      onPressed: point == null
                          ? null
                          : () => Navigator.pop(context, point),
                      child: const Text('Use this location'),
                    )),
              ])),
        ])),
      );
}
