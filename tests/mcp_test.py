import json, subprocess, sys, base64
p = subprocess.Popen([sys.executable, '-m', 'blendless.mcp'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf-8')
def rpc(i, method, params=None):
    p.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': i, 'method': method, 'params': params or {}}) + '\n'); p.stdin.flush()
    return json.loads(p.stdout.readline())
print(rpc(1, 'initialize', {'protocolVersion': '2025-06-18'})['result']['serverInfo'])
p.stdin.write(json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}) + '\n')
print([t['name'] for t in rpc(2, 'tools/list')['result']['tools']])
r = rpc(3, 'tools/call', {'name': 'run_code', 'arguments': {'code': 'print("hi")\nmodel = Group(box(1,1,1).drop().mat(tex.material(tex.bricks())), sphere(0.3).drop(1))'}})['result']
print(r['isError'], [c['type'] for c in r['content']], r['content'][0]['text'])
open('tests/out/mcp_view.png', 'wb').write(base64.b64decode(r['content'][-1]['data']))
r = rpc(4, 'tools/call', {'name': 'run_code', 'arguments': {'code': 'model = model.add(cone(0.3,0.5).drop(1.6).mat("red"))', 'render': False}})['result']
print(r['content'][-1]['text'][:80])
r = rpc(5, 'tools/call', {'name': 'load_model', 'arguments': {'path': 'examples/car.glb', 'name': 'car'}})['result']
print(r['content'][0]['text'][:200])
r = rpc(6, 'tools/call', {'name': 'view', 'arguments': {'target': 'car', 'focus': 'wheels', 'views': ['30,10'], 'wire': True}})['result']
print('view', r['isError'], len(r['content'][0].get('data', '')))
r = rpc(7, 'tools/call', {'name': 'run_code', 'arguments': {'code': '1/0'}})['result']
print('error ok', r['isError'], r['content'][0]['text'].splitlines()[-1])
p.stdin.close(); p.wait()
