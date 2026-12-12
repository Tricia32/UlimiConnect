import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:ulimi_connect/core/api_client.dart';
import 'package:ulimi_connect/core/theme.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';
import 'package:ulimi_connect/core/l10n/farmer_localization.dart';
import 'package:ulimi_connect/features/auth/farmer_login_screen.dart';
import 'package:ulimi_connect/features/market/market_prices_screen.dart';
import 'package:ulimi_connect/features/deliveries/deliveries_screen.dart';
class Demo extends ApiClient {
@override Future<ApiResponse> get(String path,{Map<String,String>? queryParams})async{
final d={'id':'1','produce':'Tomatoes','quantity':20,'unit':'crates','pickup':'Chongwe Cooperative','destination':'Soweto Market, Lusaka','status':'COLLECTED','driver_name':'Demo driver','cold_chain_required':true,'documents':[]};
return ApiResponse(200,path.endsWith('1/')?d:[d]);
}}
class Farmer extends FarmerAppController{
Farmer():super(apiClient:Demo());
@override Future<List<Map<String,dynamic>>> fetchMarketPrices()async=>[for(final c in ['Maize','Groundnuts','Soya beans','Beans']){'commodity':c,'region':'Lusaka','floor_price':c.length*48,'open_market_price':c.length*52,'unit':'ZMW/50kg'}];
}
void main(){testWidgets('capture', (t)async{
t.view.physicalSize=const Size(412,890);t.view.devicePixelRatio=1;
await t.runAsync(()async{
for(final family in ['Roboto','MaterialIcons']){
final f=FontLoader(family);
for(final name in family=='Roboto'?['Roboto-Regular.ttf','Roboto-Bold.ttf']:['MaterialIcons-Regular.otf']){
f.addFont(File('/home/sepokonayuma/development/flutter/bin/cache/artifacts/material_fonts/'+name).readAsBytes().then((b)=>ByteData.view(b.buffer)));}
await f.load();}});
final theme=agroTheme();
const style=TextStyle(fontSize:15,fontWeight:FontWeight.w700,fontFamily:'Roboto');
final android=theme.copyWith(appBarTheme:theme.appBarTheme.copyWith(titleTextStyle:theme.appBarTheme.titleTextStyle!.copyWith(fontFamily:'Roboto')),filledButtonTheme:FilledButtonThemeData(style:theme.filledButtonTheme.style!.copyWith(textStyle:const WidgetStatePropertyAll(style))),outlinedButtonTheme:OutlinedButtonThemeData(style:theme.outlinedButtonTheme.style!.copyWith(textStyle:const WidgetStatePropertyAll(style))));
final k=GlobalKey();final farmer=Farmer();
Future<void> snap(String name,[Widget? page])async{
if(page!=null)await t.pumpWidget(RepaintBoundary(key:k,child:MultiProvider(providers:[ChangeNotifierProvider.value(value:farmer as FarmerAppController),ChangeNotifierProvider.value(value:FarmerLocalizationController())],child:MaterialApp(theme:android,debugShowCheckedModeBanner:false,home:page))));
await t.pumpAndSettle();
await t.runAsync(() => Future.delayed(const Duration(milliseconds:300)));
await t.pumpAndSettle();
await t.runAsync(()async{final i=await (k.currentContext!.findRenderObject() as RenderRepaintBoundary).toImage(pixelRatio:2);File('/tmp/uc-'+name+'.png').writeAsBytesSync((await i.toByteData(format:ui.ImageByteFormat.png))!.buffer.asUint8List());});
}
await snap('prices',const MarketPricesScreen());
await snap('list',const DeliveriesScreen());
await t.tap(find.text('Request transport'));await snap('request');
await t.pageBack();await t.pumpAndSettle();
await t.tap(find.byType(ListTile).first);await snap('details');
await t.pageBack();await t.pumpAndSettle();
await snap('driver',const DriverDeliveriesScreen());
await t.tap(find.byType(ListTile).first);await snap('trip');
});}
