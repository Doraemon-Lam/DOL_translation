"""Unified task and story translation desktop interface."""
import json
import os
import queue
import re
import subprocess
import threading
import tkinter as tk
import urllib.request
from tkinter import ttk, messagebox, simpledialog
import msvcrt
import auto_quest as quest
import story_subtitles as story
from story_fragments import StoryFragments
from dictionary import load

SETTINGS = story.ROOT / 'userdata' / 'hub-settings.json'
CHAT_TONES = {
    '自然礼貌（です/ます）': '使用自然礼貌的日服网游玩家常用表达（です/ます体，自然友善、不生硬）。',
    '轻松口语（好友/公会）': '使用自然轻松的日语口语（好友或商会聊天风格，简洁友好）。',
    '游戏短句（简短直白）': '尽量简短精炼，适合游戏内聊天框直接发送。',
}


def translate_zh_to_ja(text, key='', provider='deepseek', tone='自然礼貌（です/ます）', on_usage=None):
    source = (text or '').strip()
    if not source:
        raise ValueError('请输入要翻译的中文内容')
    tone_hint = CHAT_TONES.get(tone, CHAT_TONES['自然礼貌（です/ます）'])
    if provider == 'deepseek':
        if not key:
            raise ValueError('未设置 DeepSeek 密钥')
        messages = [
            {'role': 'system', 'content': '你是《大航海时代 Online》（大航海時代Online）日服玩家的中日实时对话翻译助手。将用户输入的中文翻译成地道、自然的日语聊天内容，保留游戏专有名词、地名、玩家名和阿拉伯数字。' + tone_hint + '只输出可直接复制到游戏聊天框的日文译文，不要加引号、不要罗马音、不要任何解释。'},
            {'role': 'user', 'content': source},
        ]
        body = {'model': story.MODEL, 'stream': False, 'thinking': {'type': 'disabled'},
                'messages': messages, 'temperature': 0.3, 'max_tokens': 400}
        url = 'https://api.deepseek.com/chat/completions'
        headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key}
    elif provider == 'local-fast':
        prompt = '将以下中文翻译为自然的日语网游对话（' + tone_hint + '），只输出日文译文，不要额外解释：\n' + source
        body = {'model': quest.FAST_MODEL, 'stream': False,
                'messages': [{'role': 'user', 'content': prompt}],
                'options': {'temperature': 0.2, 'num_predict': 400}}
        url = 'http://127.0.0.1:11434/api/chat'
        headers = {'Content-Type': 'application/json'}
    else:
        raise ValueError('未知翻译模式')
    req = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'), headers=headers)
    with urllib.request.urlopen(req, timeout=90) as response:
        result = json.load(response)
    if provider == 'deepseek':
        if on_usage is not None:
            on_usage(result.get('usage'))
        choice = result['choices'][0]
        answer = (choice.get('message', {}).get('content') or '').strip()
        finished = choice.get('finish_reason') == 'stop'
    else:
        answer = (result.get('message', {}).get('content') or '').strip()
        finished = result.get('done') is True and result.get('done_reason') != 'length'
    if not finished or not answer or '<think>' in answer:
        raise ValueError('模型输出为空、截断或格式异常')
    return answer


class QuestReader:
    def __init__(self, path):
        self.path, self.previous = path, ''
        self.offset = path.stat().st_size if path.exists() else 0

    def poll(self):
        result = []
        if not self.path.exists(): return result
        if self.path.stat().st_size < self.offset:
            self.offset, self.previous = 0, ''
        with self.path.open('r', encoding='utf-8') as f:
            f.seek(self.offset)
            while True:
                start = f.tell(); line = f.readline()
                if not line.endswith('\n'):
                    f.seek(start); break
                try: text = json.loads(line).get('text', '')
                except (ValueError, AttributeError): self.previous = ''; continue
                if not isinstance(text, str): self.previous = ''; continue
                title, self.previous = self.previous, text
                if not quest.candidate(text): continue
                if (2 <= len(title) <= 32 and '\n' not in title and not title.startswith(('：', ':'))
                    and not re.search(r'[。！？!?]|(?:です|ます|ました)$', title)
                    and story.JAPANESE.search(title)):
                    result.append(('任务标题', title))
                result.append(('任务正文', text))
            self.offset = f.tell()
        return result


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError): return {}


class Hub(story.App):
    def __init__(self):
        self.root = tk.Tk(); self.root.title('大航海时代 · 翻译中心')
        self.root.geometry('1080x860'); self.root.minsize(900, 720)
        self.root.configure(bg='#101827')
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.stop = threading.Event(); self.events = queue.Queue(); self.jobs = queue.Queue(100)
        self.active = False; self.busy = False; self.chat_busy = False; self.pending = set()
        self.stats = read_json(story.STATS_PATH)
        self.config = read_json(SETTINGS)
        self.reader = story.Reader(story.LOG_DIR); self.quest_reader = QuestReader(quest.LOG)
        self.known = load(sorted((story.ROOT / 'dictionaries').glob('supplement-*.json')))
        self.task_cache = read_json(quest.CACHE)
        self.key = ''
        style = ttk.Style(self.root); style.theme_use('clam')
        style.configure('TFrame', background='#101827')
        style.configure('TLabel', background='#101827', foreground='#e5edf9', font=('Microsoft YaHei UI', 10))
        style.configure('TCheckbutton', background='#101827', foreground='#e5edf9')
        style.configure('TButton', padding=(12, 7), font=('Microsoft YaHei UI', 10))
        base = ttk.Frame(self.root, padding=20); base.pack(fill='both', expand=True)
        ttk.Label(base, text='翻译中心', font=('Microsoft YaHei UI', 24, 'bold')).pack(anchor='w')
        ttk.Label(base, text='任务与剧情统一处理 · 精确匹配词库 · 中译日对话助手 · DeepSeek Flash 非思考模式').pack(anchor='w', pady=(2, 12))
        bar = ttk.Frame(base); bar.pack(fill='x')
        self.task_on = tk.BooleanVar(value=self.config.get('task', True))
        self.story_on = tk.BooleanVar(value=self.config.get('story', True))
        ttk.Checkbutton(bar, text='任务翻译', variable=self.task_on).pack(side='left')
        ttk.Checkbutton(bar, text='剧情 / 聊天字幕', variable=self.story_on).pack(side='left', padx=15)
        self.provider = ttk.Combobox(bar, state='readonly', values=('DeepSeek Flash', '本地混元 1.8B'), width=22)
        self.provider.set(self.config.get('provider', 'DeepSeek Flash')); self.provider.pack(side='left', padx=10)
        self.toggle = ttk.Button(bar, text='开始监听', command=self.toggle_run); self.toggle.pack(side='right')
        settings = ttk.Frame(base); settings.pack(fill='x', pady=10)
        ttk.Label(settings, text='剧情颜色').pack(side='left')
        self.color_input = ttk.Entry(settings, width=27); self.color_input.pack(side='left', padx=8)
        self.color_input.insert(0, self.config.get('colors', ''))
        self.format_choice = ttk.Combobox(settings, state='readonly', values=('网页 HTML', '文本 TXT'), width=12)
        self.format_choice.set(self.config.get('format', '网页 HTML')); self.format_choice.pack(side='left')
        ttk.Button(settings, text='加载游戏汉化', command=lambda: self.run_script('Load.ps1', True)).pack(side='right')
        ttk.Button(settings, text='设置密钥', command=self.set_key).pack(side='right', padx=8)
        ttk.Label(base, text='颜色留空：白/浅灰、80aaff、7bedb6、80ffff、00cdd0、10c870、ff8080。DeepSeek 会接收筛选文字，可能含玩家聊天，并产生费用。', wraplength=1000).pack(anchor='w')
        self.status = tk.StringVar(value='已就绪。先登录游戏并加载汉化，再开始监听；下方中译日可随时使用。')
        ttk.Label(base, textvariable=self.status, wraplength=1000, foreground='#8dc6ff').pack(fill='x', pady=(10, 6))
        self.usage_text = tk.StringVar(); ttk.Label(base, textvariable=self.usage_text, wraplength=1000, foreground='#b3d7ba').pack(fill='x', pady=(0, 10))
        panels = ttk.Panedwindow(base, orient='horizontal'); panels.pack(fill='both', expand=True)
        self.views = []
        for title in ('日文原文', '中文译文'):
            frame = ttk.Frame(panels); panels.add(frame, weight=1)
            ttk.Label(frame, text=title, font=('Microsoft YaHei UI', 12, 'bold')).pack(anchor='w', pady=4)
            text = tk.Text(frame, bg='#1b2940', fg='#edf3ff', insertbackground='white', wrap='word', height=6, font=('Microsoft YaHei UI', 13), relief='flat', padx=12, pady=10)
            text.pack(fill='both', expand=True); text.configure(state='disabled'); self.views.append(text)
        chat_bar = ttk.Frame(base); chat_bar.pack(fill='x', pady=(12, 4))
        ttk.Label(chat_bar, text='中译日 · 日文对话', font=('Microsoft YaHei UI', 12, 'bold')).pack(side='left')
        self.chat_tone = ttk.Combobox(chat_bar, state='readonly', values=tuple(CHAT_TONES.keys()), width=20)
        saved_tone = self.config.get('zh_ja_tone', '自然礼貌（です/ます）')
        self.chat_tone.set(saved_tone if saved_tone in CHAT_TONES else '自然礼貌（です/ます）')
        self.chat_tone.pack(side='left', padx=(12, 8))
        self.auto_copy_ja = tk.BooleanVar(value=self.config.get('auto_copy_ja', True))
        ttk.Checkbutton(chat_bar, text='翻译后自动复制', variable=self.auto_copy_ja).pack(side='left')
        self.chat_btn = ttk.Button(chat_bar, text='翻译成日文 (Ctrl+Enter)', command=self.translate_chat)
        self.chat_btn.pack(side='right')
        ttk.Button(chat_bar, text='复制日文', command=self.copy_ja).pack(side='right', padx=8)
        chat_panels = ttk.Panedwindow(base, orient='horizontal'); chat_panels.pack(fill='x', pady=(0, 8))
        zh_frame = ttk.Frame(chat_panels); chat_panels.add(zh_frame, weight=1)
        ttk.Label(zh_frame, text='中文输入').pack(anchor='w', pady=(0, 2))
        self.zh_input = tk.Text(zh_frame, bg='#1b2940', fg='#edf3ff', insertbackground='white', wrap='word', height=3, font=('Microsoft YaHei UI', 12), relief='flat', padx=10, pady=8)
        self.zh_input.pack(fill='both', expand=True)
        self.zh_input.bind('<Control-Return>', lambda _e: (self.translate_chat(), 'break')[1])
        ja_frame = ttk.Frame(chat_panels); chat_panels.add(ja_frame, weight=1)
        ttk.Label(ja_frame, text='日文译文（可直接粘贴到游戏）').pack(anchor='w', pady=(0, 2))
        self.ja_output = tk.Text(ja_frame, bg='#16253b', fg='#bfe9ff', insertbackground='white', wrap='word', height=3, font=('Microsoft YaHei UI', 12), relief='flat', padx=10, pady=8)
        self.ja_output.pack(fill='both', expand=True)
        ttk.Label(base, text='运行记录', font=('Microsoft YaHei UI', 12, 'bold')).pack(anchor='w', pady=(6, 4))
        self.history = tk.Text(base, height=5, bg='#152033', fg='#bacce5', wrap='word', font=('Microsoft YaHei UI', 10), relief='flat', state='disabled')
        self.history.pack(fill='x')
        footer = ttk.Frame(base); footer.pack(fill='x', pady=(8, 0))
        self.top = tk.BooleanVar(value=False)
        ttk.Checkbutton(footer, text='窗口置顶', variable=self.top, command=lambda: self.root.attributes('-topmost', self.top.get())).pack(side='left')
        ttk.Button(footer, text='打开词库目录', command=lambda: os.startfile(story.ROOT / 'dictionaries')).pack(side='right')
        self.show_usage()
        threading.Thread(target=self.watch, daemon=True).start()
        threading.Thread(target=self.worker, daemon=True).start()
        self.root.after(100, self.update)

    def run_script(self, name, quiet=False):
        def run():
            args = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(story.ROOT / 'scripts' / name)]
            if quiet: args.append('-NoUi')
            try:
                code = subprocess.call(args, creationflags=subprocess.CREATE_NO_WINDOW if quiet else 0)
                self.events.put(('status', ('汉化加载完成；重开对话查看效果。' if quiet else '密钥设置窗口已关闭，下次开始监听时读取。') if code == 0 else '操作未完成，请检查游戏是否启动及权限。'))
            except Exception as exc: self.events.put(('status', str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def set_key(self):
        key = simpledialog.askstring('DeepSeek 密钥', '输入密钥，仅以当前 Windows 账户加密保存：', show='*', parent=self.root)
        if not key: return
        command = "$s=ConvertTo-SecureString ([Console]::In.ReadToEnd().Trim()) -AsPlainText -Force; ConvertFrom-SecureString $s"
        try:
            result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command], input=key, text=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
            quest.KEY_PATH.write_text(result.stdout.strip(), encoding='ascii')
            self.key = ''
            self.status.set('密钥已加密保存；下次开始监听或翻译时生效。')
        except Exception:
            self.status.set('密钥保存失败，请检查当前账户权限后重新点击设置密钥。')

    def toggle_run(self):
        if self.active:
            self.active = False; self.toggle.configure(text='开始监听')
            self.status.set('已暂停接收新文字；已开始的请求会完成并保存。'); return
        if self.busy or not self.jobs.empty():
            self.status.set('请等待上一批请求完成后再修改设置并开始。'); return
        colors = [s.strip().lstrip('#').lower() for s in self.color_input.get().split(',') if s.strip()]
        if any(not re.fullmatch('[0-9a-f]{6}', s) for s in colors):
            self.status.set('颜色请填写六位代码，用英文逗号分隔。'); return
        self.mode = 'deepseek' if self.provider.get() == 'DeepSeek Flash' else 'local-fast'
        if self.mode == 'deepseek':
            try: self.key = quest.load_key()
            except Exception: self.status.set('无法读取密钥，请点击设置密钥。'); return
        self.channels = (self.task_on.get(), self.story_on.get())
        if not any(self.channels): self.status.set('请至少启用一个翻译频道。'); return
        self.reader = story.Reader(story.LOG_DIR); self.reader.colors = set(colors) if colors else None
        self.reader.format = 'txt' if self.format_choice.get() == '文本 TXT' else 'html'
        self.quest_reader = QuestReader(quest.LOG)
        self.story_fragments = StoryFragments(quest.LOG)
        self.fragment_context = {}
        self.config = dict(
            task=self.channels[0],
            story=self.channels[1],
            provider=self.provider.get(),
            colors=self.color_input.get(),
            format=self.format_choice.get(),
            zh_ja_tone=self.chat_tone.get(),
            auto_copy_ja=self.auto_copy_ja.get(),
        )
        SETTINGS.parent.mkdir(parents=True, exist_ok=True); SETTINGS.write_text(json.dumps(self.config, ensure_ascii=False), encoding='utf-8')
        self.active = True; self.toggle.configure(text='暂停监听'); self.status.set('监听中，仅处理此刻之后出现的文字。设置修改在下次开始时生效。')

    def save_chat_prefs(self):
        self.config['zh_ja_tone'] = self.chat_tone.get()
        self.config['auto_copy_ja'] = self.auto_copy_ja.get()
        self.config['provider'] = self.provider.get()
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps(self.config, ensure_ascii=False), encoding='utf-8')
        except OSError:
            pass

    def copy_ja(self):
        text = self.ja_output.get('1.0', 'end').strip()
        if not text:
            self.status.set('日文译文为空，没有可复制的内容。'); return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update_idletasks()
        self.status.set('已复制日文到剪贴板，可直接 Ctrl+V 粘贴到游戏。')

    def translate_chat(self):
        if self.chat_busy:
            self.status.set('中译日正在翻译中，请稍候……'); return
        source = self.zh_input.get('1.0', 'end').strip()
        if not source:
            self.status.set('请先在“中文输入”框中输入想说的中文。'); return
        provider = 'deepseek' if self.provider.get() == 'DeepSeek Flash' else 'local-fast'
        key = ''
        if provider == 'deepseek':
            try:
                key = self.key or quest.load_key()
                if not key: raise ValueError('密钥为空')
                self.key = key
            except Exception:
                self.status.set('无法读取 DeepSeek 密钥，请先点击“设置密钥”。'); return
        tone = self.chat_tone.get()
        self.save_chat_prefs()
        self.chat_busy = True
        self.chat_btn.configure(state='disabled')
        self.ja_output.delete('1.0', 'end')
        self.ja_output.insert('end', '正在翻译成日文……')
        self.status.set('中译日 · 翻译中……')
        def run():
            try:
                answer = translate_zh_to_ja(source, key=key, provider=provider, tone=tone, on_usage=self.note_api_usage if provider == 'deepseek' else None)
                self.events.put(('chat_done', (source, answer)))
            except Exception as exc:
                self.events.put(('chat_err', str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def watch(self):
        while not self.stop.wait(.8):
            if not self.active: continue
            try:
                items = self.quest_reader.poll() if self.channels[0] else []
                if self.channels[1]:
                    for speaker, text in self.reader.poll():
                        self.story_fragments.observe(text)
                        items.append(('剧情 · ' + speaker, text))
                    for fragment, context in self.story_fragments.poll():
                        self.fragment_context[fragment] = context
                        items.append(('剧情分行补译', fragment))
                for channel, text in items:
                    if text in self.pending: continue
                    try: self.jobs.put_nowait((channel, text)); self.pending.add(text)
                    except queue.Full: self.events.put(('status', '队列已满，已跳过部分消息。'))
            except Exception as exc: self.events.put(('status', '读取日志失败：' + str(exc)))

    def worker(self):
        while not self.stop.is_set():
            try: channel, text = self.jobs.get(timeout=.5)
            except queue.Empty: continue
            self.busy = True; self.events.put(('start', (channel, text)))
            try:
                result = self.known.get(text)
                cached = bool(result)
                if cached:
                    self.stats['local_hits'] = self.stats.get('local_hits', 0) + 1; story.save_stats(self.stats)
                elif channel.startswith('任务'):
                    result = quest.translate(text, self.key, self.mode, self.note_api_usage)
                    self.task_cache[text] = result; quest.publish(self.task_cache)
                else:
                    if self.mode == 'deepseek': result, segments = story.translate(text, self.key, self.note_api_usage, context=self.fragment_context.get(text))
                    else: result, segments = quest.translate(text, provider='local-fast'), None
                    story.publish_story(text, result, segments)
                self.known[text] = result
                self.events.put(('done', (result, '缓存命中 · 未调用模型' if cached else '翻译完成 · 词库已保存')))
            except Exception as exc:
                status = '译文未通过内容校验；未写入词库' if isinstance(exc, ValueError) else '请求或保存失败；请检查网络、密钥及文件权限'
                self.events.put(('done', ('翻译失败：' + str(exc), status)))
            finally:
                self.pending.discard(text); self.busy = False; self.jobs.task_done()

    def update(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'start':
                    channel, text = value; self.status.set(channel + ' · 处理中')
                    self.write(self.views[0], text); self.write(self.views[1], '正在处理……')
                elif kind == 'done':
                    result, status = value; self.write(self.views[1], result); self.status.set(status)
                    self.history.configure(state='normal'); self.history.insert('end', status + '\n' + self.views[0].get('1.0', 'end').strip() + '\n' + result + '\n\n'); self.history.see('end'); self.history.configure(state='disabled'); self.show_usage()
                elif kind == 'chat_done':
                    source, ja_text = value
                    self.chat_busy = False; self.chat_btn.configure(state='normal')
                    self.ja_output.delete('1.0', 'end'); self.ja_output.insert('end', ja_text)
                    copied = ''
                    if self.auto_copy_ja.get():
                        self.root.clipboard_clear(); self.root.clipboard_append(ja_text); self.root.update_idletasks()
                        copied = ' · 已自动复制到剪贴板'
                    self.status.set('中译日完成' + copied)
                    self.history.configure(state='normal')
                    self.history.insert('end', '[中译日]\n' + source + '\n' + ja_text + '\n\n')
                    self.history.see('end'); self.history.configure(state='disabled'); self.show_usage()
                elif kind == 'chat_err':
                    self.chat_busy = False; self.chat_btn.configure(state='normal')
                    self.ja_output.delete('1.0', 'end'); self.ja_output.insert('end', '翻译失败：' + value)
                    self.status.set('中译日失败；请检查模型、网络或密钥。')
                elif kind == 'usage': self.show_usage()
                else: self.status.set(value)
        except queue.Empty: pass
        self.root.after(100, self.update)

    @staticmethod
    def write(widget, text):
        widget.configure(state='normal'); widget.delete('1.0', 'end'); widget.insert('end', text); widget.configure(state='disabled')

    def close(self):
        if self.busy or self.chat_busy or not self.jobs.empty():
            messagebox.showinfo('请求处理中', '请先暂停监听，等待当前队列处理完毕再关闭。'); return
        self.stop.set(); self.root.destroy()


if __name__ == '__main__':
    story.BIN.mkdir(parents=True, exist_ok=True)
    lock = (story.BIN / 'translation-hub.lock').open('a+b')
    try:
        lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        tk.Tk().withdraw(); messagebox.showinfo('翻译中心', '整合版已在运行，请切换到已有窗口。')
    else: Hub().root.mainloop()
