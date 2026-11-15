import * as Notifications from 'expo-notifications';
import { DarkTheme, DefaultTheme, router, Stack, ThemeProvider } from 'expo-router';
import { useEffect } from 'react';
import { useColorScheme } from 'react-native';

import '@/lib/push'; // installs the foreground notification handler

function openFromNotification(data: Record<string, unknown> | undefined) {
  if (data?.screen === 'approve') router.push('/approve');
  else if (typeof data?.person_id === 'string') router.push({ pathname: '/contact/[id]', params: { id: data.person_id } });
  else router.push('/');
}

export default function RootLayout() {
  const scheme = useColorScheme();
  const last = Notifications.useLastNotificationResponse();

  useEffect(() => {
    if (last) {
      openFromNotification(last.notification.request.content.data);
      Notifications.clearLastNotificationResponse();
    }
  }, [last]);

  return (
    <ThemeProvider value={scheme === 'dark' ? DarkTheme : DefaultTheme}>
      <Stack>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="draft/[id]" options={{ title: 'Draft' }} />
        <Stack.Screen name="contact/[id]" options={{ title: 'Contact' }} />
      </Stack>
    </ThemeProvider>
  );
}
