import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import csv
from itertools import combinations

# ===================== УТИЛІТИ =====================

def read_results_from_lr3(path):
    """Зчитування результатів з ЛР3 (файл з індивідуальними та компромісними ранжуваннями)"""
    with open(path, "r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    
    if not rows or len(rows[0]) < 3:
        raise ValueError("Некоректний формат файлу")
    
    header = rows[0]
    # Визначаємо експертів та компромісні ранжування
    expert_names = []
    consensus_names = []
    
    for col_name in header[2:]:
        if any(keyword in col_name.lower() for keyword in ['компроміс', 'медіана', 'брутфорс', 'consensus']):
            consensus_names.append(col_name)
        else:
            expert_names.append(col_name)
    
    # Зчитування даних
    objects = []
    expert_rankings = [dict() for _ in expert_names]
    consensus_rankings = [dict() for _ in consensus_names]
    
    for r in rows[1:]:
        if not r or not r[0].strip():
            continue
        
        oid = int(r[0])
        name = r[1]
        objects.append({"id": oid, "name": name})
        
        # Експертні ранжування
        for i, col_idx in enumerate(range(2, 2 + len(expert_names))):
            if col_idx < len(r) and r[col_idx].strip():
                expert_rankings[i][oid] = int(r[col_idx])
        
        # Компромісні ранжування
        for i, col_idx in enumerate(range(2 + len(expert_names), 2 + len(expert_names) + len(consensus_names))):
            if col_idx < len(r) and r[col_idx].strip():
                consensus_rankings[i][oid] = int(r[col_idx])
    
    return objects, expert_names, expert_rankings, consensus_names, consensus_rankings

def complete_order_from_ranks(ranks: dict, object_ids: list[int]) -> list[int]:
    """Створення повного порядку з часткових рангів"""
    rated = [(oid, r) for oid, r in ranks.items() if oid in object_ids]
    rated.sort(key=lambda x: x[1])
    front = [oid for oid, _ in rated]
    tail = [oid for oid in object_ids if oid not in ranks]
    return front + tail

def l1_distance(R: dict[int, int], S: dict[int, int]) -> int:
    """Відстань L1 (неспівпадання рангів)"""
    common = set(R.keys()) & set(S.keys())
    return sum(abs(R[a] - S[a]) for a in common)

def hamming_on_pairwise(orderA: list[int], orderB: list[int]) -> int:
    """Відстань Хемінга (по парах)"""
    posA = {oid: i for i, oid in enumerate(orderA)}
    posB = {oid: i for i, oid in enumerate(orderB)}
    diff = 0
    for i, j in combinations(orderA, 2):
        if (posA[i] < posA[j]) != (posB[i] < posB[j]):
            diff += 1
    return diff

def calculate_distances_matrix(objects, expert_names, expert_rankings, consensus_names, consensus_rankings):
    """Обчислення матриці відстаней від експертів до компромісних ранжувань"""
    obj_ids = [o["id"] for o in objects]
    num_experts = len(expert_names)
    num_consensus = len(consensus_names)
    
    # Матриця відстаней [експерт][компроміс]
    distances = [[0 for _ in range(num_consensus)] for _ in range(num_experts)]
    
    for i, expert_rank in enumerate(expert_rankings):
        expert_order = complete_order_from_ranks(expert_rank, obj_ids)
        
        for j, cons_rank in enumerate(consensus_rankings):
            cons_order = complete_order_from_ranks(cons_rank, obj_ids)
            
            # Визначаємо тип метрики за назвою компромісу
            cons_name = consensus_names[j].lower()
            if 'l1' in cons_name or 'неспівпадання' in cons_name:
                # Використовуємо L1
                distances[i][j] = l1_distance(expert_rank, cons_rank)
            else:
                # Використовуємо Хемінга
                distances[i][j] = hamming_on_pairwise(expert_order, cons_order)
    
    return distances

def calculate_competence_coefficients(distances):
    """
    Обчислення коефіцієнтів компетентності.
    Чим менша відстань, тим вища компетентність.
    Використовується зворотна пропорційна залежність.
    """
    num_experts = len(distances)
    num_consensus = len(distances[0]) if distances else 0
    
    # Коефіцієнти для кожного компромісу
    coefficients = [[0.0 for _ in range(num_consensus)] for _ in range(num_experts)]
    
    for j in range(num_consensus):
        # Відстані всіх експертів до j-го компромісу
        dists_for_consensus = [distances[i][j] for i in range(num_experts)]
        
        # Обчислюємо зворотні величини (додаємо 1, щоб уникнути ділення на 0)
        inverse_dists = [1.0 / (d + 1) for d in dists_for_consensus]
        
        # Нормуємо до суми 1
        total = sum(inverse_dists)
        if total > 0:
            for i in range(num_experts):
                coefficients[i][j] = inverse_dists[i] / total
        else:
            # Якщо всі відстані нескінченні, ставимо рівні коефіцієнти
            for i in range(num_experts):
                coefficients[i][j] = 1.0 / num_experts
    
    return coefficients

# ===================== GUI =====================

class LR4App:
    def __init__(self, root):
        self.root = root
        self.root.title("ЛР4 — Визначення компетентності експертів")
        self.root.geometry("1200x800")
        
        self.objects = []
        self.expert_names = []
        self.expert_rankings = []
        self.consensus_names = []
        self.consensus_rankings = []
        self.distances = []
        self.coefficients = []
        
        # Верхня панель
        top = tk.Frame(root, padx=8, pady=6)
        top.pack(fill=tk.X)
        
        ttk.Button(top, text="Зчитати результати з ЛР3 (CSV)", 
                  command=self.load_lr3_results).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Обчислити відстані", 
                  command=self.calculate_distances).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Обчислити коефіцієнти компетентності", 
                  command=self.calculate_competence).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Зберегти звіт (CSV)", 
                  command=self.save_report).pack(side=tk.RIGHT, padx=4)
        
        # Протокол
        proto_frame = tk.LabelFrame(root, text="Протокол роботи")
        proto_frame.pack(fill=tk.BOTH, expand=False, padx=8, pady=6)
        proto_scroll = ttk.Scrollbar(proto_frame)
        proto_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.proto = tk.Text(proto_frame, height=8, wrap="word", yscrollcommand=proto_scroll.set)
        self.proto.pack(fill=tk.BOTH, expand=True)
        proto_scroll.config(command=self.proto.yview)
        
        # Таблиця відстаней
        dist_frame = tk.LabelFrame(root, text="Матриця відстаней від експертів до компромісних ранжувань")
        dist_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        self.dist_table = ttk.Treeview(dist_frame, show="headings")
        dist_scroll = ttk.Scrollbar(dist_frame, orient="horizontal", command=self.dist_table.xview)
        self.dist_table.configure(xscrollcommand=dist_scroll.set)
        dist_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.dist_table.pack(fill=tk.BOTH, expand=True)
        
        # Таблиця коефіцієнтів
        coef_frame = tk.LabelFrame(root, text="Коефіцієнти компетентності експертів")
        coef_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        self.coef_table = ttk.Treeview(coef_frame, show="headings")
        coef_scroll = ttk.Scrollbar(coef_frame, orient="horizontal", command=self.coef_table.xview)
        self.coef_table.configure(xscrollcommand=coef_scroll.set)
        coef_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.coef_table.pack(fill=tk.BOTH, expand=True)
    
    def load_lr3_results(self):
        """Завантаження результатів з ЛР3"""
        path = filedialog.askopenfilename(
            filetypes=[("CSV files", "*.csv")], 
            title="Виберіть файл результатів з ЛР3"
        )
        if not path:
            return
        
        try:
            self.objects, self.expert_names, self.expert_rankings, \
            self.consensus_names, self.consensus_rankings = read_results_from_lr3(path)
            
            self.proto.insert(tk.END, f"✓ Завантажено файл: {path}\n")
            self.proto.insert(tk.END, f"  Об'єктів: {len(self.objects)}\n")
            self.proto.insert(tk.END, f"  Експертів: {len(self.expert_names)}\n")
            self.proto.insert(tk.END, f"  Компромісних ранжувань: {len(self.consensus_names)}\n")
            self.proto.insert(tk.END, f"  Експерти: {', '.join(self.expert_names)}\n")
            self.proto.insert(tk.END, f"  Компроміси: {', '.join(self.consensus_names)}\n")
            self.proto.insert(tk.END, "-" * 80 + "\n")
            self.proto.see(tk.END)
            
            messagebox.showinfo("OK", 
                f"Завантажено:\n"
                f"  Об'єктів: {len(self.objects)}\n"
                f"  Експертів: {len(self.expert_names)}\n"
                f"  Компромісів: {len(self.consensus_names)}"
            )
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося зчитати файл:\n{str(e)}")
    
    def calculate_distances(self):
        """Обчислення матриці відстаней"""
        if not self.expert_names:
            messagebox.showwarning("Увага", "Спочатку завантажте результати з ЛР3")
            return
        
        try:
            self.distances = calculate_distances_matrix(
                self.objects, self.expert_names, self.expert_rankings,
                self.consensus_names, self.consensus_rankings
            )
            
            self.proto.insert(tk.END, "✓ Обчислено матрицю відстаней\n")
            self.proto.insert(tk.END, "-" * 80 + "\n")
            self.proto.see(tk.END)
            
            self.show_distances_table()
            messagebox.showinfo("OK", "Матрицю відстаней обчислено успішно")
        except Exception as e:
            messagebox.showerror("Помилка", f"Помилка обчислення:\n{str(e)}")
    
    def show_distances_table(self):
        """Відображення таблиці відстаней"""
        cols = ["Експерт"] + self.consensus_names
        self.dist_table.configure(columns=cols)
        
        for c in cols:
            self.dist_table.heading(c, text=c)
            width = 250 if c == "Експерт" else 180
            self.dist_table.column(c, width=width, anchor="center")
        
        self.dist_table.delete(*self.dist_table.get_children())
        
        for i, expert_name in enumerate(self.expert_names):
            row = [expert_name] + [str(self.distances[i][j]) for j in range(len(self.consensus_names))]
            self.dist_table.insert("", tk.END, values=row)
    
    def calculate_competence(self):
        """Обчислення коефіцієнтів компетентності"""
        if not self.distances:
            messagebox.showwarning("Увага", "Спочатку обчисліть матрицю відстаней")
            return
        
        try:
            self.coefficients = calculate_competence_coefficients(self.distances)
            
            self.proto.insert(tk.END, "✓ Обчислено коефіцієнти компетентності\n")
            self.proto.insert(tk.END, "  Метод: зворотна пропорційна залежність від відстані\n")
            self.proto.insert(tk.END, "  Нормування: сума коефіцієнтів = 1 для кожного компромісу\n")
            
            # Перевірка сум
            for j in range(len(self.consensus_names)):
                total = sum(self.coefficients[i][j] for i in range(len(self.expert_names)))
                self.proto.insert(tk.END, f"  Сума для '{self.consensus_names[j]}': {total:.6f}\n")
            
            self.proto.insert(tk.END, "-" * 80 + "\n")
            self.proto.see(tk.END)
            
            self.show_coefficients_table()
            messagebox.showinfo("OK", "Коефіцієнти компетентності обчислено успішно")
        except Exception as e:
            messagebox.showerror("Помилка", f"Помилка обчислення:\n{str(e)}")
    
    def show_coefficients_table(self):
        """Відображення таблиці коефіцієнтів"""
        cols = ["Експерт"] + self.consensus_names
        self.coef_table.configure(columns=cols)
        
        for c in cols:
            self.coef_table.heading(c, text=c)
            width = 250 if c == "Експерт" else 180
            self.coef_table.column(c, width=width, anchor="center")
        
        self.coef_table.delete(*self.coef_table.get_children())
        
        for i, expert_name in enumerate(self.expert_names):
            row = [expert_name] + [f"{self.coefficients[i][j]:.6f}" for j in range(len(self.consensus_names))]
            self.coef_table.insert("", tk.END, values=row)
    
    def save_report(self):
        """Збереження звіту"""
        if not self.distances or not self.coefficients:
            messagebox.showwarning("Увага", "Спочатку виконайте всі обчислення")
            return
        
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            title="Зберегти звіт ЛР4"
        )
        if not path:
            return
        
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                
                # Заголовок
                w.writerow(["ЗВІТ З ЛАБОРАТОРНОЇ РОБОТИ №4"])
                w.writerow(["Визначення компетентності експертів"])
                w.writerow([])
                
                # Матриця відстаней
                w.writerow(["МАТРИЦЯ ВІДСТАНЕЙ"])
                w.writerow(["Експерт"] + self.consensus_names)
                for i, expert_name in enumerate(self.expert_names):
                    row = [expert_name] + [self.distances[i][j] for j in range(len(self.consensus_names))]
                    w.writerow(row)
                w.writerow([])
                
                # Коефіцієнти компетентності
                w.writerow(["КОЕФІЦІЄНТИ КОМПЕТЕНТНОСТІ"])
                w.writerow(["Експерт"] + self.consensus_names)
                for i, expert_name in enumerate(self.expert_names):
                    row = [expert_name] + [f"{self.coefficients[i][j]:.6f}" for j in range(len(self.consensus_names))]
                    w.writerow(row)
                w.writerow([])
                
                # Перевірка сум
                w.writerow(["ПЕРЕВІРКА (сума коефіцієнтів по кожному компромісу)"])
                sums = []
                for j in range(len(self.consensus_names)):
                    total = sum(self.coefficients[i][j] for i in range(len(self.expert_names)))
                    sums.append(f"{total:.6f}")
                w.writerow(["Компроміс"] + self.consensus_names)
                w.writerow(["Сума"] + sums)
            
            self.proto.insert(tk.END, f"✓ Звіт збережено: {path}\n")
            self.proto.insert(tk.END, "-" * 80 + "\n")
            self.proto.see(tk.END)
            
            messagebox.showinfo("OK", f"Звіт успішно збережено:\n{path}")
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося зберегти файл:\n{str(e)}")

if __name__ == "__main__":
    root = tk.Tk()
    app = LR4App(root)
    root.mainloop()

