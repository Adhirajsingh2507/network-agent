import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

import { api } from './api';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

/** Ask permission, get the Expo push token and register it with the laptop. Returns a status message. */
export async function registerForPush(): Promise<string> {
  if (!Device.isDevice) return 'Push needs a real phone.';
  if (Platform.OS === 'android') {
    // Android 13+: a channel must exist before the permission prompt can appear.
    await Notifications.setNotificationChannelAsync('default', {
      name: 'Run updates',
      importance: AndroidImportance.HIGH,
      vibrationPattern: [0, 200, 150, 200],
    });
  }
  let { status } = await Notifications.getPermissionsAsync();
  if (status !== 'granted') status = (await Notifications.requestPermissionsAsync()).status;
  if (status !== 'granted') return 'Notifications are blocked in Android settings.';
  const projectId = Constants?.expoConfig?.extra?.eas?.projectId ?? Constants?.easConfig?.projectId;
  if (!projectId) return 'No EAS projectId yet (run `eas init`). Push disabled.';
  try {
    const { data } = await Notifications.getExpoPushTokenAsync({ projectId });
    await api('/devices', { method: 'POST', body: { token: data } });
    return 'Push notifications on.';
  } catch (e) {
    return `Push registration failed: ${(e as Error).message}`;
  }
}
