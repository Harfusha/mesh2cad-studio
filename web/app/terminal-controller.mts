export interface TerminalSocket {
  readyState: number;
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  onerror: ((event: Event) => void) | null;
  send(value: string): void;
  close(): void;
}

export interface TerminalSocketConstructor {
  readonly OPEN: number;
  new(url: string): TerminalSocket;
}

export interface TerminalElements {
  status: HTMLElement;
  connectButton: HTMLButtonElement;
  clearButton: HTMLButtonElement;
  screen: HTMLPreElement;
  input: HTMLInputElement;
  sendButton: HTMLButtonElement;
}

export interface TerminalControllerOptions {
  elements: TerminalElements;
  location: Pick<Location, 'protocol' | 'host'>;
  WebSocket: TerminalSocketConstructor;
  translate(key: string): string;
  bindText(element: Element | null, render: () => string): void;
  report(message: () => string): void;
}

export function setupTerminalController(options: TerminalControllerOptions): void {
  const { elements, location, WebSocket, translate, bindText, report } = options;
  const { status, connectButton, clearButton, screen, input, sendButton } = elements;
  let socket: TerminalSocket | null = null;
  let disconnectRequested = false;

  const connect = (): void => {
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    let failed = false;
    disconnectRequested = false;
    bindText(status, () => translate('app.termConnect.connecting'));
    status.className = 'status terminal-status is-connecting';
    bindText(connectButton, () => translate('app.termConnect.disconnect.terminal'));
    const current = new WebSocket(`${protocol}//${location.host}/api/v1/terminal/ws`);
    socket = current;
    current.onopen = () => {
      bindText(status, () => translate('app.termConnect.connected'));
      status.className = 'status terminal-status is-connected';
      input.disabled = sendButton.disabled = false;
      screen.removeAttribute('data-i18n');
      screen.textContent = '';
    };
    current.onmessage = event => {
      screen.textContent += String(event.data);
      screen.scrollTop = screen.scrollHeight;
    };
    current.onclose = event => {
      if (!disconnectRequested && (failed || event.code === 1011)) {
        bindText(status, () => translate('app.termConnect.connection.error'));
        status.className = 'status terminal-status is-error';
      } else {
        bindText(status, () => translate('ui.terminal-status.disconnected'));
        status.className = 'status terminal-status';
      }
      input.disabled = sendButton.disabled = true;
      bindText(connectButton, () => translate('app.termConnect.connect.terminal'));
      if (socket === current) socket = null;
    };
    current.onerror = () => { failed = true; };
  };

  const send = (): void => {
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      report(() => translate('app.termSend.terminal.is.not.connected'));
      return;
    }
    const value = input.value;
    if (!value) return;
    socket.send(`${value}\n`);
    input.value = '';
  };

  connectButton.onclick = () => {
    if (!socket) {
      connect();
      return;
    }
    disconnectRequested = true;
    socket.close();
  };
  clearButton.onclick = () => { screen.textContent = ''; };
  sendButton.onclick = send;
  input.onkeydown = event => { if (event.key === 'Enter') send(); };
}
