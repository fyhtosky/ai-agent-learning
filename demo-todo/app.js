// ====== 纯前端 TODO 应用 ======

const list = document.getElementById("todo-list");
const input = document.getElementById("todo-input");
const addBtn = document.getElementById("add-btn");

/**
 * 添加一条待办事项到任务列表
 * @param {string} text - 待办内容
 */
function addTodo(text) {
  const trimmed = text.trim();
  if (!trimmed) return; // 忽略空内容

  const li = document.createElement("li");
  li.textContent = trimmed;

  const delBtn = document.createElement("button");
  delBtn.textContent = "✕";
  delBtn.className = "delete-btn";
  delBtn.addEventListener("click", () => li.remove());

  li.appendChild(delBtn);
  list.appendChild(li);
}

// 点击“添加”按钮：读取输入框内容并插入列表
addBtn.addEventListener("click", () => {
  addTodo(input.value);
  input.value = "";
  input.focus();
});

// 支持按回车键快速添加
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    addTodo(input.value);
    input.value = "";
  }
});
