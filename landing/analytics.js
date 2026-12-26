if (location.origin === 'https://sergree.github.io' && location.pathname.startsWith('/matchering/')) {
  const beacon = document.createElement('script');
  beacon.dataset.cfBeacon = '{"token": "40aee160c31f4ae18e61f1103ef5b861"}';
  beacon.src = 'https://static.cloudflareinsights.com/beacon.min.js';
  document.head.append(beacon);
}
