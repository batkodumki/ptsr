import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import csv
import json
from typing import List, Dict

class Lab4Application:
    def __init__(self, root):
        self.root = root
        self.root.title("Лабораторна робота №4 - Визначення компетентності експертів")
        self.root.geometry("1000x700")
        
        self.expert_rankings = []
        self.expert_names = []
        self.object_names = []
        self.compromise_rankings = {}
        self.distances = []
        self.competence = []
        
        self.create_widgets()
    
    def create_widgets(self):
        # Фрейм для завантаження файлів
        load_frame = ttk.LabelFrame(self.root, text="Завантаження даних", padding=10)
        load_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(load_frame, text="Завантажити CSV з результатами Lab3", 
                  command=self.load_csv).pack(side=tk.LEFT, padx=5)
        
        # Фрейм для виведення інформації про дані
        info_frame = ttk.LabelFrame(self.root, text="Інформація про дані", padding=10)
        info_frame.pack(fill=tk.X, padx=10, pady=5)
        
        self.info_text = tk.Text(info_frame, height=8, font=("Arial", 9))
        self.info_text.pack(fill=tk.BOTH, expand=True)
        
        # Фрейм для кнопок обчислення
        calc_frame = ttk.Frame(self.root, padding=10)
        calc_frame.pack(fill=tk.X, padx=10)
        
        ttk.Button(calc_frame, text="Обчислити відстані та компетентність", 
                  command=self.calculate_all, style="Accent.TButton").pack(side=tk.LEFT, padx=5)
        ttk.Button(calc_frame, text="Очистити", 
                  command=self.clear_all).pack(side=tk.LEFT, padx=5)
        ttk.Button(calc_frame, text="Зберегти результати", 
                  command=self.save_results).pack(side=tk.LEFT, padx=5)
        
        # Область для виведення результатів
        result_frame = ttk.LabelFrame(self.root, text="Результати", padding=10)
        result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        self.result_text = scrolledtext.ScrolledText(result_frame, height=20, 
                                                     font=("Courier", 9))
        self.result_text.pack(fill=tk.BOTH, expand=True)
    
    def load_csv(self):
        """Завантаження CSV файлу з результатами Lab3"""
        filename = filedialog.askopenfilename(
            title="Виберіть CSV файл",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        
        if not filename:
            return
        
        try:
            self.expert_rankings = []
            self.expert_names = []
            self.object_names = []
            self.compromise_rankings = {}
            
            with open(filename, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                # Отримуємо імена експертів з заголовків
                fieldnames = reader.fieldnames
                expert_cols = [col for col in fieldnames if col.startswith('Expert_')]
                self.expert_names = expert_cols
                
                # Читаємо дані
                rows = list(reader)
                
                # Зчитуємо назви об'єктів
                self.object_names = [row['name'] for row in rows]
                
                # Зчитуємо експертні ранжування
                for expert_col in expert_cols:
                    ranking = [int(row[expert_col]) for row in rows]
                    self.expert_rankings.append(ranking)
                
                # Зчитуємо компромісні ранжування
                self.compromise_rankings = {
                    'K1_r': [int(row['L1 / адитивний (сума)']) for row in rows],
                    'K2_r': [int(row['L1 / мінімакс (макс)']) for row in rows],
                    'K1_h': [int(row['Хемінга / адитивний (сума)']) for row in rows],
                    'K2_h': [int(row['Хемінга / мінімакс (макс)']) for row in rows]
                }
            
            messagebox.showinfo("Успіх", 
                              f"Завантажено:\n"
                              f"- {len(self.object_names)} об'єктів\n"
                              f"- {len(self.expert_rankings)} експертів\n"
                              f"- 4 компромісних ранжування")
            self.display_loaded_data()
        
        except Exception as e:
            messagebox.showerror("Помилка", f"Не вдалося завантажити файл:\n{str(e)}")
    
    def display_loaded_data(self):
        """Відображення завантажених даних"""
        self.info_text.delete(1.0, tk.END)
        
        self.info_text.insert(tk.END, "=== ОБ'ЄКТИ ===\n")
        for i, name in enumerate(self.object_names, 1):
            self.info_text.insert(tk.END, f"{i}. {name}\n")
        
        self.info_text.insert(tk.END, "\n=== ЕКСПЕРТНІ РАНЖУВАННЯ ===\n")
        for i, (name, ranking) in enumerate(zip(self.expert_names, self.expert_rankings)):
            self.info_text.insert(tk.END, f"{name}: {ranking}\n")
        
        self.info_text.insert(tk.END, "\n=== КОМПРОМІСНІ РАНЖУВАННЯ ===\n")
        self.info_text.insert(tk.END, f"K1_r (L1 / Адитивний): {self.compromise_rankings['K1_r']}\n")
        self.info_text.insert(tk.END, f"K2_r (L1 / Мінімакс): {self.compromise_rankings['K2_r']}\n")
        self.info_text.insert(tk.END, f"K1_h (Хемінга / Адитивний): {self.compromise_rankings['K1_h']}\n")
        self.info_text.insert(tk.END, f"K2_h (Хемінга / Мінімакс): {self.compromise_rankings['K2_h']}\n")
    
    def ranking_to_vector(self, ranking: List[int]) -> List[int]:
        """Перетворення ранжування в вектор парних порівнянь"""
        n = len(ranking)
        vector = []
        for i in range(n):
            for j in range(i + 1, n):
                if ranking[i] < ranking[j]:
                    vector.append(1)
                else:
                    vector.append(0)
        return vector
    
    def distance_rank(self, rank1: List[int], rank2: List[int]) -> int:
        """Відстань за метрикою неспівпадання рангів (L1)"""
        return sum(abs(r1 - r2) for r1, r2 in zip(rank1, rank2))
    
    def distance_hamming(self, rank1: List[int], rank2: List[int]) -> int:
        """Відстань за метрикою Хемінга"""
        vec1 = self.ranking_to_vector(rank1)
        vec2 = self.ranking_to_vector(rank2)
        return sum(abs(v1 - v2) for v1, v2 in zip(vec1, vec2))
    
    def calculate_all(self):
        """Обчислення всіх відстаней та коефіцієнтів"""
        if not self.expert_rankings:
            messagebox.showwarning("Увага", "Спочатку завантажте CSV файл з даними")
            return
        
        # Обчислення відстаней
        self.distances = []
        for i, (name, exp_rank) in enumerate(zip(self.expert_names, self.expert_rankings)):
            dist = {
                'expert': name,
                'K1_r': self.distance_rank(exp_rank, self.compromise_rankings['K1_r']),
                'K2_r': self.distance_rank(exp_rank, self.compromise_rankings['K2_r']),
                'K1_h': self.distance_hamming(exp_rank, self.compromise_rankings['K1_h']),
                'K2_h': self.distance_hamming(exp_rank, self.compromise_rankings['K2_h'])
            }
            self.distances.append(dist)
        
        # Обчислення коефіцієнтів компетентності
        self.calculate_competence()
        
        # Відображення результатів
        self.display_results()
    
    def calculate_competence(self):
        """Обчислення коефіцієнтів компетентності"""
        metrics = ['K1_r', 'K2_r', 'K1_h', 'K2_h']
        self.competence = []
        
        for i, dist in enumerate(self.distances):
            comp = {'expert': dist['expert']}
            
            for metric in metrics:
                dist_values = [d[metric] for d in self.distances]
                
                if dist[metric] == 0:
                    inv_dist = float('inf')
                else:
                    inv_dist = 1.0 / dist[metric]
                
                sum_inv = sum(1.0/d if d > 0 else float('inf') for d in dist_values)
                
                if sum_inv == float('inf') or inv_dist == float('inf'):
                    zero_count = sum(1 for d in dist_values if d == 0)
                    comp[metric] = 1.0 / zero_count if dist[metric] == 0 else 0.0
                else:
                    comp[metric] = inv_dist / sum_inv
            
            self.competence.append(comp)
    
    def display_results(self):
        """Відображення результатів обчислень"""
        self.result_text.delete(1.0, tk.END)
        
        # Таблиця відстаней
        self.result_text.insert(tk.END, "=" * 90 + "\n")
        self.result_text.insert(tk.END, "ТАБЛИЦЯ ВІДСТАНЕЙ ДО КОМПРОМІСНИХ РАНЖУВАНЬ\n")
        self.result_text.insert(tk.END, "=" * 90 + "\n\n")
        
        header = f"{'Експерт':<15} {'L1/Адитив':<15} {'L1/Мінімакс':<15} {'Хемінг/Адитив':<15} {'Хемінг/Мінімакс':<15}\n"
        self.result_text.insert(tk.END, header)
        self.result_text.insert(tk.END, "-" * 90 + "\n")
        
        for dist in self.distances:
            line = f"{dist['expert']:<15} {dist['K1_r']:<15} {dist['K2_r']:<15} " \
                   f"{dist['K1_h']:<15} {dist['K2_h']:<15}\n"
            self.result_text.insert(tk.END, line)
        
        # Пояснення метрик
        self.result_text.insert(tk.END, "\nПояснення стовпців:\n")
        self.result_text.insert(tk.END, "  L1/Адитив     - відстань до компромісу (метрика L1, адитивний критерій)\n")
        self.result_text.insert(tk.END, "  L1/Мінімакс   - відстань до компромісу (метрика L1, мінімаксний критерій)\n")
        self.result_text.insert(tk.END, "  Хемінг/Адитив - відстань до компромісу (метрика Хемінга, адитивний критерій)\n")
        self.result_text.insert(tk.END, "  Хемінг/Мінімакс - відстань до компромісу (метрика Хемінга, мінімаксний критерій)\n")
        
        # Таблиця коефіцієнтів компетентності
        self.result_text.insert(tk.END, "\n" + "=" * 90 + "\n")
        self.result_text.insert(tk.END, "КОЕФІЦІЄНТИ КОМПЕТЕНТНОСТІ ЕКСПЕРТІВ\n")
        self.result_text.insert(tk.END, "=" * 90 + "\n\n")
        
        header = f"{'Експерт':<15} {'L1/Адитив':<15} {'L1/Мінімакс':<15} {'Хемінг/Адитив':<15} {'Хемінг/Мінімакс':<15}\n"
        self.result_text.insert(tk.END, header)
        self.result_text.insert(tk.END, "-" * 90 + "\n")
        
        for comp in self.competence:
            line = f"{comp['expert']:<15} {comp['K1_r']:<15.4f} {comp['K2_r']:<15.4f} " \
                   f"{comp['K1_h']:<15.4f} {comp['K2_h']:<15.4f}\n"
            self.result_text.insert(tk.END, line)
        
        self.result_text.insert(tk.END, "\nПримітка: Чим менша відстань, тим вищий коефіцієнт компетентності\n")
        
        # Перевірка суми коефіцієнтів
        self.result_text.insert(tk.END, "\n" + "=" * 90 + "\n")
        self.result_text.insert(tk.END, "ПЕРЕВІРКА: СУМА КОЕФІЦІЄНТІВ (має дорівнювати 1.0000)\n")
        self.result_text.insert(tk.END, "=" * 90 + "\n\n")
        
        metrics_names = {
            'K1_r': 'L1 / Адитивний',
            'K2_r': 'L1 / Мінімакс',
            'K1_h': 'Хемінга / Адитивний',
            'K2_h': 'Хемінга / Мінімакс'
        }
        
        for metric, name in metrics_names.items():
            total = sum(comp[metric] for comp in self.competence)
            self.result_text.insert(tk.END, f"{name:<30}: {total:.6f}\n")
        
        # Аналіз компетентності
        self.result_text.insert(tk.END, "\n" + "=" * 90 + "\n")
        self.result_text.insert(tk.END, "РЕЙТИНГ ЕКСПЕРТІВ ЗА КОМПЕТЕНТНІСТЮ\n")
        self.result_text.insert(tk.END, "=" * 90 + "\n")
        
        for metric, name in metrics_names.items():
            self.result_text.insert(tk.END, f"\nЗа критерієм '{name}':\n")
            sorted_experts = sorted(self.competence, key=lambda x: x[metric], reverse=True)
            for i, exp in enumerate(sorted_experts, 1):
                self.result_text.insert(tk.END, 
                    f"  {i}. {exp['expert']:<15} - коефіцієнт: {exp[metric]:.4f}\n")
    
    def clear_all(self):
        """Очищення всіх даних"""
        self.expert_rankings = []
        self.expert_names = []
        self.object_names = []
        self.compromise_rankings = {}
        self.distances = []
        self.competence = []
        
        self.info_text.delete(1.0, tk.END)
        self.result_text.delete(1.0, tk.END)
    
    def save_results(self):
        """Збереження результатів у файли"""
        if not self.distances or not self.competence:
            messagebox.showwarning("Увага", "Спочатку виконайте обчислення")
            return
        
        # Збереження в JSON
        filename = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialfile="lab4_results.json"
        )
        
        if filename:
            results = {
                'object_names': self.object_names,
                'expert_names': self.expert_names,
                'expert_rankings': self.expert_rankings,
                'compromise_rankings': self.compromise_rankings,
                'distances': self.distances,
                'competence': self.competence
            }
            
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
            
            # Збереження текстового звіту
            txt_filename = filename.replace('.json', '.txt')
            with open(txt_filename, 'w', encoding='utf-8') as f:
                f.write(self.result_text.get(1.0, tk.END))
            
            # Збереження CSV з результатами
            csv_filename = filename.replace('.json', '_results.csv')
            with open(csv_filename, 'w', encoding='utf-8', newline='') as f:
                writer = csv.writer(f)
                
                # Заголовок
                writer.writerow(['Експерт', 
                               'L1_Адитивний_відстань', 'L1_Мінімакс_відстань', 
                               'Хемінга_Адитивний_відстань', 'Хемінга_Мінімакс_відстань',
                               'L1_Адитивний_компетентність', 'L1_Мінімакс_компетентність',
                               'Хемінга_Адитивний_компетентність', 'Хемінга_Мінімакс_компетентність'])
                
                # Дані
                for dist, comp in zip(self.distances, self.competence):
                    writer.writerow([
                        dist['expert'],
                        dist['K1_r'], dist['K2_r'], dist['K1_h'], dist['K2_h'],
                        f"{comp['K1_r']:.6f}", f"{comp['K2_r']:.6f}",
                        f"{comp['K1_h']:.6f}", f"{comp['K2_h']:.6f}"
                    ])
            
            messagebox.showinfo("Успіх", 
                              f"Результати збережено:\n"
                              f"- {filename}\n"
                              f"- {txt_filename}\n"
                              f"- {csv_filename}")

def main():
    root = tk.Tk()
    app = Lab4Application(root)
    root.mainloop()

if __name__ == "__main__":
    main()