import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import csv
import time
from itertools import combinations, permutations

# ===================== УТИЛІТИ ЛР3 =====================

def read_rank_matrix_csv(path):
    """
    Формат: id,name,Expert1,Expert2,...
    Інтерпретація:
      - Порожня/некоректна/<=0 клітинка => об'єкт у цього експерта ВИДАЛЕНО (не бере участі).
      - Додатнє ціле => ранг.
    Повертає: objects, experts, ranks_by_expert
      objects: [{"id": int, "name": str}, ...]
      experts: ["Expert1", ...]
      ranks_by_expert: List[Dict[oid->rank]] (видалені просто відсутні у dict)
    """
    with open(path, "r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows or len(rows[0]) < 3:
        raise ValueError("Очікується формат: id,name,Expert1,...")

    header = rows[0]
    experts = header[2:]
    objects = []
    ranks_by_expert = [dict() for _ in experts]

    for r in rows[1:]:
        if not r or len(r) < 2:
            continue
        try:
            oid = int(r[0])
        except Exception:
            continue
        name = r[1]
        objects.append({"id": oid, "name": name})
        for k, cell in enumerate(r[2:]):
            if k >= len(ranks_by_expert):
                break
            s = str(cell).strip()
            if not s:
                # порожньо => видалено (просто не додаємо ключ)
                continue
            try:
                rnk = int(float(s))
            except Exception:
                # некоректно => видалено
                continue
            if rnk <= 0:
                # нуль/від’ємне => видалено
                continue
            ranks_by_expert[k][oid] = rnk
    return objects, experts, ranks_by_expert


def complete_order_from_ranks(ranks: dict, object_ids: list[int]) -> list[int]:
    """Будує повний порядок: спершу відсортовані наявні ранги, далі все, чого нема у цього експерта."""
    rated = [(oid, r) for oid, r in ranks.items() if oid in object_ids]
    rated.sort(key=lambda x: x[1])
    front = [oid for oid, _ in rated]
    tail = [oid for oid in object_ids if oid not in ranks]
    return front + tail


def l1_distance(R: dict[int,int], S: dict[int,int]) -> int:
    """L1 по спільних ключах (ранги мають бути перенормовані)."""
    common = set(R.keys()) & set(S.keys())
    return sum(abs(R[a] - S[a]) for a in common)


def order_to_rankmap(order_ids: list[int]) -> dict[int,int]:
    return {oid: i+1 for i, oid in enumerate(order_ids)}


def hamming_on_pairwise(orderA: list[int], orderB: list[int]) -> int:
    """Хемінг на парних порівняннях для повних порядків."""
    posA = {oid: i for i, oid in enumerate(orderA)}
    posB = {oid: i for i, oid in enumerate(orderB)}
    diff = 0
    for i, j in combinations(orderA, 2):
        if (posA[i] < posA[j]) != (posB[i] < posB[j]):
            diff += 1
    return diff


# ===== НОВА МОДЕЛЬ РАНЖУВАННЯ (як у «новому» рішенні) =====

def items_not_deleted_by_any(objects, ranks_by_expert):
    """Залишаємо лише ті oid, які присутні в КОЖНОГО експерта (тобто ніхто не видалив)."""
    obj_ids = [o["id"] for o in objects]
    keep = []
    for oid in obj_ids:
        ok_all = True
        for R in ranks_by_expert:
            if oid not in R:  # відсутній => видалено цим експертом
                ok_all = False
                break
        if ok_all:
            keep.append(oid)
    return keep


def renormalize_per_expert_on_subset(ranks_by_expert, subset_ids):
    """
    Для кожного експерта будуємо перенормовані ранги 1..M лише на subset_ids,
    у порядку зростання початкових ранґів. Повертає список dict {oid->new_rank}.
    """
    renorm = []
    for R in ranks_by_expert:
        rated = [(oid, R[oid]) for oid in subset_ids if oid in R]
        rated.sort(key=lambda x: x[1])
        renorm.append({oid: i+1 for i, (oid, _) in enumerate(rated)})
    return renorm


# ===== ВІДСТАНІ ДО КОМПРОМІСУ З УРАХУВАННЯМ ПЕРЕНОРМУВАННЯ =====

def distances_to_consensus_L1(consensus_order, renorm_rankmaps):
    cons_ranks = order_to_rankmap(consensus_order)
    d = [l1_distance(cons_ranks, R) for R in renorm_rankmaps]
    return d, sum(d), (max(d) if d else 0)


def distances_to_consensus_hamming(consensus_order, renorm_rankmaps, subset_ids):
    # для Хемінга потрібні повні порядки
    expert_orders = []
    for R in renorm_rankmaps:
        order = [oid for oid in subset_ids]           # стартуємо з subset
        order.sort(key=lambda x: R.get(x, 10**9))     # на випадок якихось збоїв
        expert_orders.append(order)
    d = [hamming_on_pairwise(consensus_order, EO) for EO in expert_orders]
    return d, sum(d), (max(d) if d else 0)


# ===== ЗБЕРЕЖЕННЯ CSV (ДОДАНО) =====

def save_all_rankings_and_consensus_csv(path, objects, experts, ranks_by_expert, variants):
    """
    Записує CSV з колонками:
      id, name, <експерти...>, <компроміси...>
    - Для експертів: якщо об'єкт видалений у цього експерта (oid відсутній у dict) -> порожнє поле.
    - Для компромісів: порядок перетворюється у ранги (1..N) по oid.
    """
    obj_ids = [o["id"] for o in objects]
    name_by_id = {o["id"]: o["name"] for o in objects}

    # підготуємо мапи рангів для кожного компромісу
    cons_cols = []
    for title, order in variants:
        cons_rankmap = {oid: i + 1 for i, oid in enumerate(order)}
        cons_cols.append((title, cons_rankmap))

    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        # заголовок: id, name, експерти..., компроміси...
        w.writerow(["id", "name"] + experts + [t for t, _ in cons_cols])

        for oid in obj_ids:
            row = [oid, name_by_id.get(oid, "")]
            # значення експертів
            for R in ranks_by_expert:
                row.append(R.get(oid, ""))   # якщо oid немає у R -> видалений => ""
            # значення компромісів
            for _, CR in cons_cols:
                row.append(CR.get(oid, ""))  # якщо oid не увійшов у компроміс -> ""
            w.writerow(row)


# ===================== БРУТФОРС (повний перебір) =====================

def bruteforce_consensus(objects, ranks_by_expert, metric: str, criterion: str,
                         progress_callback=None, progress_step=300000):
    """
    ТЕПЕР: працюємо лише з об'єктами, які ніхто не видалив, та з перенормованими рангами експертів.
    metric: "L1" або "H"
    criterion: "sum" (адитивний) або "max" (мінімакс)
    progress_callback(checked, best_value, best_order, best_dists, final=False)
    """
    # 1) Вибрати підмножину для компромісу
    subset_ids = items_not_deleted_by_any(objects, ranks_by_expert)
    if not subset_ids:
        # нічого рахувати
        return [], 0, [], 0, 0.0

    # 2) Перенормувати ранги на subset
    renorm_rankmaps = renormalize_per_expert_on_subset(ranks_by_expert, subset_ids)

    # 3) Підготувати допоміжні представлення для метрик
    if metric == "L1":
        expert_maps = [dict(R) for R in renorm_rankmaps]  # {oid->renorm rank}
        def dist_to_order(order):
            cons_map = order_to_rankmap(order)
            return [l1_distance(cons_map, R) for R in expert_maps]
    else:  # Hamming
        expert_orders = []
        for R in renorm_rankmaps:
            order = list(subset_ids)
            order.sort(key=lambda x: R.get(x, 10**9))
            expert_orders.append(order)
        def dist_to_order(order):
            return [hamming_on_pairwise(order, EO) for EO in expert_orders]

    n = len(subset_ids)
    checked = 0
    best_order = None
    best_value = None
    best_dists = None

    t0 = time.perf_counter()
    for order in permutations(subset_ids, n):
        checked += 1
        dists = dist_to_order(order)
        value = sum(dists) if criterion == "sum" else (max(dists) if dists else 0)
        if best_value is None or value < best_value:
            best_value = value
            best_order = list(order)
            best_dists = dists
        if progress_callback is not None and (checked % progress_step == 0):
            try:
                progress_callback(checked, best_value, best_order, best_dists)
            except Exception:
                pass

    elapsed = time.perf_counter() - t0
    if progress_callback is not None:
        try:
            progress_callback(checked, best_value, best_order, best_dists, final=True)
        except Exception:
            pass
    return best_order, best_value, best_dists, checked, elapsed


# ===================== GUI =====================

class LR3App:
    def __init__(self, root):
        self.root = root
        self.root.title("ЛР3 — Колективне ранжування")
        self.root.geometry("1150x760")

        self.objects = []
        self.experts = []
        self.ranks_by_expert = []   # список dict; відсутність ключа => видалено
        self.consensus_variants = []

        self.style = ttk.Style(self.root)
        self.base_font_size = 10
        self.base_row_height = 24

        top = tk.Frame(root, padx=8, pady=6)
        top.pack(fill=tk.X)

        ttk.Button(top, text="Зчитати файл з ЛР2 (CSV)", command=self.load_lr2_csv).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Показати індивідуальні ранжування", command=self.show_table).pack(side=tk.LEFT, padx=4)

        ttk.Separator(top, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=10)

        # Масштаб (зум)
        tk.Label(top, text="Масштаб:").pack(side=tk.LEFT, padx=(4, 2))
        self.zoom = tk.DoubleVar(value=1.0)
        ttk.Scale(top, from_=0.8, to=1.6, variable=self.zoom, command=lambda _=None: self.apply_zoom()).pack(
            side=tk.LEFT, padx=6, ipadx=40)
        self.zoom_lbl = tk.Label(top, text="100%")
        self.zoom_lbl.pack(side=tk.LEFT)

        ttk.Separator(top, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=10)

        # Метрика для брутфорсу
        tk.Label(top, text="Метрика:").pack(side=tk.LEFT)
        self.metric = tk.StringVar(value="L1")
        ttk.Radiobutton(top, text="Неспівпадання рангів (L1)", value="L1", variable=self.metric).pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(top, text="Хемінга (по парах)", value="H", variable=self.metric).pack(side=tk.LEFT, padx=4)

        # Критерій для брутфорсу
        tk.Label(top, text="Критерій:").pack(side=tk.LEFT, padx=(10, 2))
        self.crit = tk.StringVar(value="sum")
        ttk.Radiobutton(top, text="Адитивний (сума)", value="sum", variable=self.crit).pack(side=tk.LEFT)
        ttk.Radiobutton(top, text="Мінімакс (макс)", value="max", variable=self.crit).pack(side=tk.LEFT)

        ttk.Button(top, text="Повний перебір (брютфорс)", command=self.run_bruteforce).pack(side=tk.LEFT, padx=10)

        ttk.Separator(top, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=10)

        # Редактор рангів експерта
        ttk.Button(top, text="Редагувати ранги експерта", command=self.open_expert_editor).pack(side=tk.LEFT, padx=4)

        ttk.Button(top, text="Зберегти результати (CSV)", command=self.save_all_csv).pack(side=tk.RIGHT, padx=6)

        # Протокол
        proto_frame = tk.LabelFrame(root, text="Протокол")
        proto_frame.pack(fill=tk.BOTH, expand=False, padx=8, pady=6)
        self.proto = tk.Text(proto_frame, height=10, wrap="word")
        self.proto.pack(fill=tk.BOTH, expand=True)

        # Таблиця
        table_frame = tk.LabelFrame(root, text="Індивідуальні та компромісні ранжування")
        table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        self.table = ttk.Treeview(table_frame, show="headings")
        self.table.pack(fill=tk.BOTH, expand=True)

        self.apply_zoom()

    # ---------- Масштаб ----------
    def apply_zoom(self):
        z = float(self.zoom.get())
        self.zoom_lbl.config(text=f"{int(round(z*100))}%")
        font_size = max(8, int(self.base_font_size * z))
        row_h = max(18, int(self.base_row_height * z))
        self.style.configure("Treeview", rowheight=row_h, font=("Arial", font_size))
        self.style.configure("Treeview.Heading", font=("Arial", max(9, int(font_size*1.05)), "bold"))
        self.proto.configure(font=("Courier New", font_size))

    # ---------- IO ----------
    def load_lr2_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv")], title="Виберіть CSV ЛР2")
        if not path:
            return
        try:
            self.objects, self.experts, self.ranks_by_expert = read_rank_matrix_csv(path)
            messagebox.showinfo("OK", f"Зчитано: {len(self.objects)} об'єктів, експертів: {len(self.experts)}")
            self.show_table()
        except Exception as e:
            messagebox.showerror("Помилка читання", str(e))

    # ---------- ІЛЮСТРАЦІЯ ----------
    def show_table(self):
        if not self.objects:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return
        cols = ["id", "name"] + self.experts + [t for (t, _) in self.consensus_variants]
        self.table.configure(columns=cols)
        for c in cols:
            self.table.heading(c, text=c)
            self.table.column(c, width=120 if c != "name" else 320, anchor="center")
        self.table.delete(*self.table.get_children())
        name_by_id = {o["id"]: o["name"] for o in self.objects}
        cons_maps = [(t, order_to_rankmap(order)) for (t, order) in self.consensus_variants]

        for o in self.objects:
            row = [o["id"], name_by_id[o["id"]]]
            for R in self.ranks_by_expert:
                if o["id"] in R:
                    row.append(R.get(o["id"], ""))  # показуємо фактичний ранг
                else:
                    row.append("❌")  # видалено цим експертом
            for _, CR in cons_maps:
                row.append(CR.get(o["id"], ""))
            self.table.insert("", tk.END, values=row)

    # ---------- РЕДАКТОР РАНГІВ ЕКСПЕРТА ----------
    def open_expert_editor(self):
        if not self.experts:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return

        obj_ids = [o["id"] for o in self.objects]
        id2name = {o["id"]: o["name"] for o in self.objects}

        win = tk.Toplevel(self.root)
        win.title("Редактор індивідуальних рангів")
        win.geometry("600x520")
        win.grab_set()

        top = tk.Frame(win)
        top.pack(fill=tk.X, padx=10, pady=8)
        tk.Label(top, text="Експерт:").pack(side=tk.LEFT)
        expert_combo = ttk.Combobox(top, state="readonly", values=self.experts, width=40)
        expert_combo.current(0)
        expert_combo.pack(side=tk.LEFT, padx=8)

        mid = tk.Frame(win)
        mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        tk.Label(mid, text="Відсортуйте об'єкти (верх = кращий ранг). Видалені не входять до списку:").pack(anchor="w")
        lb = tk.Listbox(mid, height=18)
        lb.pack(fill=tk.BOTH, expand=True, pady=6)

        # Кнопки
        btns = tk.Frame(win)
        btns.pack(fill=tk.X, padx=10, pady=8)
        ttk.Button(btns, text="↑ Вгору", width=12, command=lambda: self._move_up(lb)).pack(side=tk.LEFT, padx=3)
        ttk.Button(btns, text="↓ Вниз", width=12, command=lambda: self._move_down(lb)).pack(side=tk.LEFT, padx=3)
        ttk.Button(btns, text="Позначити видалення/повернути", command=lambda: toggle_delete()).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Зберегти ранги", command=lambda: apply_changes()).pack(side=tk.RIGHT, padx=3)
        ttk.Button(btns, text="Закрити", command=win.destroy).pack(side=tk.RIGHT, padx=3)

        # локальний стан для цього експерта:
        def load_expert(idx):
            lb.delete(0, tk.END)
            R = self.ranks_by_expert[idx]
            # у списку показуємо лише НЕ видалені (тобто присутні в R)
            order = complete_order_from_ranks(R, obj_ids)
            order = [oid for oid in order if oid in R]
            for oid in order:
                lb.insert(tk.END, f"[{oid}] {id2name[oid]}")

        def toggle_delete():
            # видалити/повернути поточний елемент зі списку експерта
            idx = expert_combo.current()
            if idx < 0: return
            sel = lb.curselection()
            if not sel: return
            pos = sel[0]
            text = lb.get(pos)
            oid = int(text.split("]")[0][1:])
            R = self.ranks_by_expert[idx]
            if oid in R:
                # зробити "видаленим": прибрати ключ
                del R[oid]
                lb.delete(pos)
            else:
                # повернути як найгірший (ставимо ранг = 1 + кількість уже не-видалених)
                new_rank = 1 + len(R)
                R[oid] = new_rank
                lb.insert(tk.END, f"[{oid}] {id2name[oid]}")

        def apply_changes():
            idx = expert_combo.current()
            if idx < 0: return
            R = {}
            for i in range(lb.size()):
                text = lb.get(i)
                oid = int(text.split("]")[0][1:])
                R[oid] = i + 1
            # Зберігаємо: всі, що не в списку — видалені (просто відсутні ключі)
            self.ranks_by_expert[idx] = R
            messagebox.showinfo("OK", f"Ранги для {self.experts[idx]} збережено.")
            self.show_table()

        expert_combo.bind("<<ComboboxSelected>>", lambda e: load_expert(expert_combo.current()))
        load_expert(0)

    def _move_up(self, lb: tk.Listbox):
        sel = lb.curselection()
        if not sel:
            return
        i = sel[0]
        if i == 0:
            return
        text = lb.get(i)
        lb.delete(i)
        lb.insert(i - 1, text)
        lb.selection_set(i - 1)

    def _move_down(self, lb: tk.Listbox):
        sel = lb.curselection()
        if not sel:
            return
        i = sel[0]
        if i == lb.size() - 1:
            return
        text = lb.get(i)
        lb.delete(i)
        lb.insert(i + 1, text)
        lb.selection_set(i + 1)

    # ---------- ПОВНИЙ ПЕРЕБІР ----------
    def run_bruteforce(self):
        if not self.objects:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return

        n_all = len(self.objects)
        if n_all > 9:
            ans = messagebox.askyesno(
                "Попередження",
                f"Увага: загалом об'єктів {n_all}. Повний перебір по підмножині 'не видалених усіма' може бути великим.\n"
                "Це може тривати довго. Продовжити?")
            if not ans:
                return

        metric = self.metric.get()
        criterion = self.crit.get()

        def progress_callback(checked, best_value, best_order, best_dists, final=False):
            if final:
                self.proto.insert(tk.END, f"[ПРОГРЕС] Готово. Перевірено: {checked}\n")
            else:
                self.proto.insert(tk.END, f"[ПРОГРЕС] Перевірено: {checked} перестановок\n")
            self.proto.see(tk.END)
            self.root.update_idletasks()

        order, best_value, dists, checked, elapsed = bruteforce_consensus(
            self.objects, self.ranks_by_expert, metric, criterion,
            progress_callback=progress_callback, progress_step=300000
        )

        mname = "L1" if metric == "L1" else "Хемінга"
        cname = "адитивний (сума)" if criterion == "sum" else "мінімакс (макс)"
        title = f"{mname} / {cname}"

        self.proto.insert(tk.END, f" Метрика: {mname} | Критерій: {cname}\n")
        self.proto.insert(tk.END, f"Перевірено перестановок: {checked}\n")
        self.proto.insert(tk.END, f"Найкраще значення цілі: {best_value}\n")
        self.proto.insert(tk.END, f"Відстані до експертів: {dists}\n")
        self.proto.insert(tk.END, f"Час обчислення: {elapsed:.6f} с\n")
        self.proto.insert(tk.END, "-"*60 + "\n"); self.proto.see(tk.END)

        # додати у таблицю як ще один «компроміс»
        if order:
            self.consensus_variants = [(t, o) for (t, o) in self.consensus_variants if t != title]
            self.consensus_variants.append((title, order))
            self.show_table()

    # ---------- ЗАПИС РЕЗУЛЬТАТІВ ----------
    def save_all_csv(self):
        if not self.objects:
            messagebox.showwarning("Увага", "Спершу зчитайте файл ЛР2.")
            return
        if not self.consensus_variants:
            messagebox.showwarning("Увага", "Спершу обчисліть хоча б один компроміс.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            filetypes=[("CSV files","*.csv")],
                                            title="Зберегти результати")
        if not path:
            return
        try:
            save_all_rankings_and_consensus_csv(path, self.objects, self.experts,
                                                self.ranks_by_expert, self.consensus_variants)
            messagebox.showinfo("OK", f"Збережено: {path}")
        except Exception as e:
            messagebox.showerror("Помилка збереження", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = LR3App(root)
    root.mainloop()
