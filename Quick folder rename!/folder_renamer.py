#!/usr/bin/env python3
"""
Folder Renamer - Simple GUI to add "1" to all subfolder names
"""

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import sys

class FolderRenamer:
    def __init__(self, root):
        self.root = root
        self.root.title("Folder Renamer")
        self.root.geometry("600x500")
        self.root.resizable(True, True)
        
        # Selected folder path
        self.selected_folder = ""
        
        self.setup_ui()
    
    def setup_ui(self):
        """Set up the user interface"""
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        
        # Title
        title_label = ttk.Label(main_frame, text="Folder Renamer", font=("Arial", 16, "bold"))
        title_label.grid(row=0, column=0, columnspan=3, pady=(0, 20))
        
        # Folder selection
        ttk.Label(main_frame, text="Select Folder:").grid(row=1, column=0, sticky=tk.W, pady=5)
        
        self.folder_var = tk.StringVar()
        self.folder_entry = ttk.Entry(main_frame, textvariable=self.folder_var, state="readonly", width=50)
        self.folder_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=(5, 5), pady=5)
        
        self.browse_btn = ttk.Button(main_frame, text="Browse", command=self.browse_folder)
        self.browse_btn.grid(row=1, column=2, pady=5)
        
        # Preview section
        ttk.Label(main_frame, text="Folders to rename:", font=("Arial", 12, "bold")).grid(row=2, column=0, sticky=tk.W, pady=(20, 5))
        
        # Listbox with scrollbar
        list_frame = ttk.Frame(main_frame)
        list_frame.grid(row=3, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        
        self.folder_listbox = tk.Listbox(list_frame, height=15)
        self.folder_listbox.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.folder_listbox.yview)
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.folder_listbox.configure(yscrollcommand=scrollbar.set)
        
        # Buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=4, column=0, columnspan=3, pady=20)
        
        self.rename_btn = ttk.Button(button_frame, text="Rename All Folders", command=self.rename_folders, state="disabled")
        self.rename_btn.pack(side=tk.LEFT, padx=5)
        
        self.clear_btn = ttk.Button(button_frame, text="Clear", command=self.clear_selection)
        self.clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Status label
        self.status_var = tk.StringVar()
        self.status_label = ttk.Label(main_frame, textvariable=self.status_var, foreground="blue")
        self.status_label.grid(row=5, column=0, columnspan=3, pady=10)
        
        # Configure grid weights for resizing
        main_frame.rowconfigure(3, weight=1)
    
    def browse_folder(self):
        """Open folder selection dialog"""
        folder_path = filedialog.askdirectory(title="Select the folder containing subfolders to rename")
        
        if folder_path:
            self.selected_folder = folder_path
            self.folder_var.set(folder_path)
            self.load_folders()
            self.rename_btn.config(state="normal")
            self.status_var.set(f"Found {len(self.get_folders())} subfolder(s)")
    
    def get_folders(self):
        """Get list of subfolders in the selected directory"""
        if not self.selected_folder:
            return []
        
        try:
            items = os.listdir(self.selected_folder)
            folders = [item for item in items if os.path.isdir(os.path.join(self.selected_folder, item))]
            return folders
        except Exception as e:
            messagebox.showerror("Error", f"Error reading folder: {str(e)}")
            return []
    
    def load_folders(self):
        """Load folders into the listbox"""
        self.folder_listbox.delete(0, tk.END)
        folders = self.get_folders()
        
        for folder in folders:
            new_name = folder + "1"
            self.folder_listbox.insert(tk.END, f"{folder} → {new_name}")
    
    def clear_selection(self):
        """Clear the current selection"""
        self.selected_folder = ""
        self.folder_var.set("")
        self.folder_listbox.delete(0, tk.END)
        self.rename_btn.config(state="disabled")
        self.status_var.set("")
    
    def rename_folders(self):
        """Rename all subfolders by adding '1' to their names"""
        if not self.selected_folder:
            messagebox.showwarning("Warning", "Please select a folder first.")
            return
        
        folders = self.get_folders()
        if not folders:
            messagebox.showinfo("Info", "No subfolders found in the selected directory.")
            return
        
        # Confirm action
        result = messagebox.askyesno(
            "Confirm Rename", 
            f"Are you sure you want to rename {len(folders)} folder(s) by adding '1' to their names?"
        )
        
        if not result:
            return
        
        renamed_count = 0
        errors = []
        
        # Rename each folder
        for folder_name in folders:
            try:
                old_path = os.path.join(self.selected_folder, folder_name)
                new_name = folder_name + "1"
                new_path = os.path.join(self.selected_folder, new_name)
                
                # Check if the new name already exists
                if os.path.exists(new_path):
                    errors.append(f"'{folder_name}' → '{new_name}' (already exists)")
                    continue
                
                # Rename the folder
                os.rename(old_path, new_path)
                renamed_count += 1
                
            except Exception as e:
                errors.append(f"'{folder_name}': {str(e)}")
        
        # Show results
        if renamed_count > 0:
            self.status_var.set(f"Successfully renamed {renamed_count} folder(s)!")
            messagebox.showinfo("Success", f"Successfully renamed {renamed_count} folder(s).")
            # Refresh the folder list
            self.load_folders()
        
        if errors:
            error_msg = "Some errors occurred:\n\n" + "\n".join(errors)
            messagebox.showerror("Errors", error_msg)

def main():
    """Main function"""
    root = tk.Tk()
    app = FolderRenamer(root)
    root.mainloop()

if __name__ == "__main__":
    main()
