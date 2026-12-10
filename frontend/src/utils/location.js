// Reads the device location for trusted attendance (27 Nov 2026).
// Browsers only share location on a secure page (https://, or localhost while testing).

export function getDeviceLocation({ timeout = 15000 } = {}) {
  return new Promise((resolve, reject) => {
    if (!window.isSecureContext) {
      reject(new Error('Location only works on a secure (https) address. Please ask the office to open WorkHub over https.'));
      return;
    }
    if (!navigator.geolocation) {
      reject(new Error('This browser cannot share your location. Please use Chrome, Edge or Safari, or your phone.'));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({
        latitude: Number(pos.coords.latitude.toFixed(6)),
        longitude: Number(pos.coords.longitude.toFixed(6)),
        accuracy: Math.round(pos.coords.accuracy || 0),
      }),
      (err) => {
        const msg = {
          1: 'Location permission is blocked. Click the lock icon next to the address bar, allow Location, then try again.',
          2: 'Your location could not be found. Turn on location/GPS (or Wi-Fi) and try again.',
          3: 'Finding your location took too long. Please try again.',
        }[err.code] || 'Could not read your location. Please try again.';
        reject(new Error(msg));
      },
      { enableHighAccuracy: true, timeout, maximumAge: 0 },
    );
  });
}

export const mapLink = (lat, lng) => `https://www.google.com/maps?q=${lat},${lng}`;
