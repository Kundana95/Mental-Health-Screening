const PRINT_ROOT_ID = 'mindful-print-root';

export async function printReportElement(element) {
  if (!element?.isConnected || !element.textContent?.trim()) return false;

  clearPrintReport();
  const printRoot = document.createElement('div');
  printRoot.id = PRINT_ROOT_ID;
  const copy = element.cloneNode(true);
  copy.classList.remove('is-printing-report');
  const brand = copy.querySelector('.assessment-report__print-brand');
  if (brand) {
    printRoot.classList.add('mindful-print-all-in-one');
    brand.after(copy.querySelector('h2'));
    // Repeating table edges supply vertical margins without browser headers or footers.
    const pageStyle = document.createElement('style');
    pageStyle.media = 'print';
    pageStyle.textContent = '@page { margin: 0; }';
    const frame = document.createElement('table');
    frame.className = 'mindful-print-frame';
    frame.createTHead().insertRow().insertCell();
    frame.createTBody().insertRow().insertCell().append(copy);
    frame.createTFoot().insertRow().insertCell();
    printRoot.append(pageStyle, frame);
  } else {
    printRoot.append(copy);
  }
  document.body.append(printRoot);
  document.body.classList.add('print-report');
  element.classList.add('is-printing-report');
  try {
    if (document.fonts?.ready) {
      await Promise.race([document.fonts.ready, new Promise(resolve => setTimeout(resolve, 1000))]);
    }
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    if (!element.isConnected || !element.textContent?.trim()) {
      clearPrintReport(element);
      return false;
    }
    window.print();
    return true;
  } catch (error) {
    clearPrintReport(element);
    throw error;
  }
}

export function clearPrintReport(element) {
  document.body.classList.remove('print-report');
  document.getElementById(PRINT_ROOT_ID)?.remove();
  element?.classList.remove('is-printing-report');
}
