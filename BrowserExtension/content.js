// TrustCheckout Browser Scan — content script.
//
// Runs in every page (declared in manifest.json). It does nothing
// on its own: only when the popup asks, it returns the live
// rendered DOM of the page the user is viewing. Nothing is sent
// anywhere until the user clicks "Scan this page" in the popup.

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message && message.type === 'TC_GET_HTML') {
    sendResponse({
      html: document.documentElement.outerHTML,
      title: document.title,
      url: location.href,
    });
  }
  // Synchronous reply: no async response follows.
  return false;
});
