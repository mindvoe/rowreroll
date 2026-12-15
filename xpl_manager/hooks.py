"""XPL Hook to Setting mappings and constants."""

from typing import Final

# Hook to setting key mapping (comprehensive)
HOOK_TO_SETTING: Final[dict[str, str]] = {
    # Android ID hooks
    "PrivacyEx.SettingsSecure.getString/android_id": "unique.android.id",
    "PrivacyEx.ID/Call/android_id": "unique.android.id",
    "PrivacyEx.ID/Query/android_id": "unique.android.id",
    "PrivacyEx.ID/Settings/Cache(ArrayMap)/android_id": "unique.android.id",
    "PrivacyEx.ID/Settings/Cache(HashMap)/android_id": "unique.android.id",
    "PrivacyEx.ID/Settings/advertising_id": "unique.android.id",
    "Setting:call:[settings]:unique.android.id": "unique.android.id",

    # DRM ID hooks
    "PrivacyEx.MediaDrm.getPropertyByteArray": "unique.drm.id",

    # Advertising ID hooks
    "PrivacyEx.AdvertisingIdClient$Info.getId": "unique.google.advertising.id",
    "PrivacyEx.AdvertisingIdClient$Info(id,scope)": "unique.open.anon.advertising.id",
    "PrivacyEx.Google/Ad/BinderProxy.transact": "unique.google.advertising.id",
    "PrivacyEx.Google/AppSetId/Binder.execTransact": "unique.app.set.id",
    "Setting:com.google.android.gms.ads.identifier.internal.IAdvertisingIdService": "unique.google.advertising.id",

    # OAID/VAID/AAID hooks
    "PrivacyEx.ID/Miui/Query/oaid": "unique.open.anon.advertising.id",
    "PrivacyEx.ID/Miui/Query/vaid": "unique.app.va.id",
    "PrivacyEx.ID/Miui/Query/aaid": "unique.app.anon.id",
    "PrivacyEx.ID/Settings/OAID": "unique.open.anon.advertising.id",
    "PrivacyEx.ID/Settings/VAID": "unique.app.va.id",
    "PrivacyEx.ID/Settings/AAID": "unique.app.anon.id",
    "PrivacyEx.KeyguardManager.obtainOaid": "unique.open.anon.advertising.id",
    "PrivacyEx.KeyguardManager.obtainVaid": "unique.app.va.id",
    "PrivacyEx.KeyguardManager.obtainAaid": "unique.app.anon.id",

    # IMEI/MEID hooks
    "PrivacyEx.TelephonyManager.getImei": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getImei/slot": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getMeid": "cell.unique.meid.1",
    "PrivacyEx.TelephonyManager.getMeid/slot": "cell.unique.meid.1",
    "PrivacyEx.TelephonyManager.getDeviceId": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getDeviceId/slot": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getDeviceIdDs": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getDeviceIdDs/slot": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getDeviceIdGemini": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getDeviceIdGemini/slot": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getPrimaryImei": "cell.unique.imei.1",
    "PrivacyEx.GSMPhone.getDeviceId": "cell.unique.imei.1",
    "PrivacyEx.GSMPhone.getDeviceId/slot": "cell.unique.imei.1",
    "PrivacyEx.PhoneProxy.getDeviceId": "cell.unique.imei.1",
    "PrivacyEx.PhoneProxy.getDeviceId/slot": "cell.unique.imei.1",
    "PrivacyEx.PhoneSubInfo.getDeviceId": "cell.unique.imei.1",
    "PrivacyEx.PhoneSubInfo.getDeviceId/slot": "cell.unique.imei.1",
    "PrivacyEx.TelephonyManager.getDeviceSoftwareVersion": "cell.unique.imei.1",

    # Serial/Build hooks
    "PrivacyEx.Build.SERIAL": "unique.serial.no",
    "PrivacyEx.Build.getSerial": "unique.serial.no",
    "PrivacyEx.ID/Properties/SERIALS": "unique.serial.no",
    "PrivacyEx.ID/Serial/Files": "unique.serial.no",
    "PrivacyEx.Filter/Shell/serial": "unique.serial.no",
    "PrivacyEx.Filter/Shell/boot_id": "unique.boot.id",

    # GSF ID hooks
    "PrivacyEx.ID/Query/gsf_id": "unique.gsf.id",

    # Bluetooth hooks
    "PrivacyEx.BluetoothAdapter.getAddress": "unique.bluetooth.address",
    "PrivacyEx.InputDevice.getBluetoothAddress": "unique.bluetooth.address",
    "PrivacyEx.ID/Call/bluetooth_name": "unique.bluetooth.name",

    # Network hooks
    "PrivacyEx.WifiManager.getConnectionInfo/Spoof": "unique.network.mac.address",
    "PrivacyEx.WifiManager.getDhcpInfo/Spoof": "network.gateway",
    "PrivacyEx.WifiInfo(WifiInfo)/Spoof": "unique.network.mac.address",
    "PrivacyEx.WifiInfo(WifiInfo, long)/Spoof": "unique.network.mac.address",
    "PrivacyEx.WifiInfo.getIpAddress/Spoof": "network.host.address",
    "PrivacyEx.WifiInfo.createFromParcel/Spoof": "unique.network.mac.address",
    "PrivacyEx.WifiInfo.writeToParcel/Spoof": "unique.network.mac.address",
    "PrivacyEx.ConnectivityManager.getLinkProperties/Spoof": "network.gateway",
    "PrivacyEx.LinkProperties(LinkProperties)/Spoof": "network.gateway",
    "PrivacyEx.LinkProperties(LinkProperties, bool)/Spoof": "network.gateway",
    "PrivacyEx.LinkProperties.createFromParcel/Spoof": "network.gateway",
    "PrivacyEx.LinkProperties.writeToParcel/Spoof": "network.gateway",
    "PrivacyEx.NetworkInterface.getInetAddresses/Spoof": "network.host.address",
    "PrivacyEx.InterfaceAddress.getAddress/Spoof": "network.host.address",
    "PrivacyEx.DhcpInfo(DhcpInfo)/Spoof": "network.gateway",
    "PrivacyEx.DhcpInfo.createFromParcel/Spoof": "network.gateway",
    "PrivacyEx.DhcpInfo.writeToParcel/Spoof": "network.gateway",
    "PrivacyEx.BlockGuardOs.open/NetworkInterfaces/IPV6": "unique.network.mac.address",
    "PrivacyEx.BlockGuardOs.getifaddrs/Spoof": "unique.network.mac.address",
    "PrivacyEx.BlockGuardOs.ioctlInetAddress/Spoof": "unique.network.mac.address",
    "PrivacyEx.ForwardingOs.getifaddrs/Spoof": "unique.network.mac.address",
    "PrivacyEx.ForwardingOs.ioctlInetAddress/Spoof": "unique.network.mac.address",
    "PrivacyEx.Linux.getifaddrs/Spoof": "unique.network.mac.address",
    "PrivacyEx.Linux.ioctlInetAddress/Spoof": "unique.network.mac.address",

    # SIM/Subscriber hooks
    "PrivacyEx.ID/Call/DeviceNames": "cell.unique.subscriber.id.1",
    "PrivacyEx.ID/Query/DeviceNames": "cell.unique.subscriber.id.1",
    "PrivacyEx.ID/Call/pay_session_id": "settings.unique.pay.session.id",
    "PrivacyEx.ID/Query/pay_session_id": "settings.unique.pay.session.id",
    "PrivacyEx.ID/Call/baidu_ids": "settings.unique.baidu.device.id.1",
    "PrivacyEx.ID/Query/baidu_ids": "settings.unique.baidu.device.id.1",
    "PrivacyEx.ID/Call/GUID_uuid": "unique.guid.uuid",
    "PrivacyEx.ID/Properties/VBMETA_DIGEST": "props.unique.vbmeta.digest",

    # Facebook/other ID hooks
    "PrivacyEx.ID/Query/Facebook": "unique.facebook.advertising.id",
    "PrivacyEx.ID/Miui/Query/uuid": "unique.guid.uuid",

    # Account/Other hooks
    "PrivacyEx.Spoof/Account.createFromParcel": "unique.account.email",
    "PrivacyEx.DoorDash/JSONObject.put(string)": "unique.account.email",
    "PrivacyEx.File.list/Network": "unique.network.mac.address",
    "PrivacyEx.File.listFiles/Network": "unique.network.mac.address",
    "PrivacyEx.File.list/FileNameFilter/Network": "unique.network.mac.address",
    "PrivacyEx.File.listFiles/FileNameFilter/Network": "unique.network.mac.address",
    "PrivacyEx.File.listFiles/FileFilter/Network": "unique.network.mac.address",
}

# Key identifiers for active profile detection
ACTIVE_PROFILE_KEYS: Final[list[str]] = [
    "device.model",
    "unique.android.id",
    "unique.drm.id",
]

# Default timezone/locale settings
DEFAULT_LOCALE: Final[dict[str, str]] = {
    "zone.timezone.id": "Atlantic/Reykjavik",
    "zone.country.code": "ISL",
    "zone.country.name": "Iceland",
    "zone.language.tag": "is-IS",
    "zone.language.iso": "is",
    "zone.language.name": "Icelandic",
    "zone.timezone.offset": "GMT+0",
    "zone.timezone.display.name": "Greenwich Mean Time",
    "network.allowed.list": "*",
    "network.interfaces.allowed.list": "wlan0",
    "apps.allow.list": "*",
    "apps.block.list": "",
    "user.agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36",
}