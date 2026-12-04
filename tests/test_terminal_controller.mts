import assert from 'node:assert/strict';
import test from 'node:test';
import {
  setupTerminalController,
  type TerminalElements,
  type TerminalSocketConstructor,
} from '../web/app/terminal-controller.mts';

interface SocketLike {
  readyState: number;
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  onerror: ((event: Event) => void) | null;
  send(value: string): void;
  close(): void;
}
interface FakeElement {
  className: string;
  disabled: boolean;
  value: string;
  textContent: string;
  scrollTop: number;
  scrollHeight: number;
  removedAttributes: string[];
  onclick: (() => void) | null;
  onkeydown: ((event: { key: string }) => void) | null;
  removeAttribute(name: string): void;
}
class FakeSocket implements SocketLike {
  static readonly OPEN = 1;
  static instances: FakeSocket[] = [];
  readyState = 0;
  onopen: SocketLike['onopen'] = null;
  onmessage: SocketLike['onmessage'] = null;
  onclose: SocketLike['onclose'] = null;
  onerror: SocketLike['onerror'] = null;
  readonly sent: string[] = [];
  closed = false;
  readonly url: string;
  constructor(url: string) { this.url = url; FakeSocket.instances.push(this); }
  send(value: string): void { this.sent.push(value); }
  close(): void { this.closed = true; }
}

function element(): FakeElement {
  const result: FakeElement = {
    className: '', disabled: true, value: '', textContent: '', scrollTop: 0, scrollHeight: 40,
    removedAttributes: [], onclick: null, onkeydown: null,
    removeAttribute(name) { result.removedAttributes.push(name); },
  };
  return result;
}

function fixture(protocol = 'http:', host = '127.0.0.1:8123') {
  FakeSocket.instances = [];
  const elements = {
    status: element(), connectButton: element(), clearButton: element(), screen: element(),
    input: element(), sendButton: element(),
  };
  const reported: string[] = [];
  setupTerminalController({
    elements: elements as unknown as TerminalElements,
    location: { protocol, host },
    WebSocket: FakeSocket as unknown as TerminalSocketConstructor,
    translate: (key) => key,
    bindText(target, render) { if (target) target.textContent = render(); },
    report: (render) => reported.push(render()),
  });
  return { elements, reported };
}

test('terminal connects to the same host, sends lines, appends output and reports failed close', () => {
  const { elements, reported } = fixture();
  elements.connectButton.onclick?.();
  const socket = FakeSocket.instances[0]!;
  assert.equal(socket.url, 'ws://127.0.0.1:8123/api/v1/terminal/ws');
  assert.equal(elements.status.textContent, 'app.termConnect.connecting');
  assert.equal(elements.connectButton.textContent, 'app.termConnect.disconnect.terminal');

  socket.readyState = FakeSocket.OPEN;
  socket.onopen?.(new Event('open'));
  assert.equal(elements.status.textContent, 'app.termConnect.connected');
  assert.equal(elements.input.disabled, false);
  assert.equal(elements.sendButton.disabled, false);
  assert.ok(elements.screen.removedAttributes.includes('data-i18n'));
  socket.onmessage?.({ data: 'hello\r\n' } as MessageEvent);
  assert.equal(elements.screen.textContent, 'hello\r\n');
  assert.equal(elements.screen.scrollTop, elements.screen.scrollHeight);

  elements.input.value = 'dir';
  elements.sendButton.onclick?.();
  assert.deepEqual(socket.sent, ['dir\n']);
  assert.equal(elements.input.value, '');
  elements.input.onkeydown?.({ key: 'Enter' });
  assert.deepEqual(socket.sent, ['dir\n']);

  socket.onclose?.({ code: 1011 } as CloseEvent);
  assert.equal(elements.status.textContent, 'app.termConnect.connection.error');
  assert.equal(elements.input.disabled, true);
  assert.equal(elements.sendButton.disabled, true);
  assert.equal(elements.connectButton.textContent, 'app.termConnect.connect.terminal');
  elements.sendButton.onclick?.();
  assert.deepEqual(reported, ['app.termSend.terminal.is.not.connected']);
});

test('terminal uses secure websocket and explicit disconnect stays a normal close', () => {
  const { elements } = fixture('https:', 'studio.local');
  elements.screen.textContent = 'old output';
  elements.connectButton.onclick?.();
  const socket = FakeSocket.instances[0]!;
  assert.equal(socket.url, 'wss://studio.local/api/v1/terminal/ws');
  elements.connectButton.onclick?.();
  assert.equal(socket.closed, true);
  socket.onclose?.({ code: 1011 } as CloseEvent);
  assert.equal(elements.status.textContent, 'ui.terminal-status.disconnected');
  assert.equal(elements.status.className, 'status terminal-status');
  elements.clearButton.onclick?.();
  assert.equal(elements.screen.textContent, '');
});
