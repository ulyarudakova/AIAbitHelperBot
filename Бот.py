import pdfplumber
import pandas as pd
import requests
from bs4 import BeautifulSoup
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# ========================
# 1️⃣ Парсинг PDF и создание CSV
# ========================
pdf_files = [
    (r"C:\Users\ulyan\Downloads\УчебныйПланИИ.pdf", "Искусственный интеллект"),
    (r"C:\Users\ulyan\Downloads\УправлениеИИ.pdf", "Управление ИИ-продуктами")
]

all_data = []

for pdf_path, program_name in pdf_files:
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            table = page.extract_table()
            if not table:
                continue
            for row in table:
                if len(row) < 4:
                    continue
                semester = row[0].strip() if row[0] else ''
                discipline = row[1].strip() if row[1] else ''
                hours = row[3].strip() if len(row) > 3 and row[3] else ''
                if semester.lower() in ['семестр', 'номер'] or not semester or not discipline:
                    continue
                all_data.append({
                    "Семестр": semester,
                    "Дисциплина": discipline,
                    "Часы": hours,
                    "Программа": program_name
                })

df = pd.DataFrame(all_data)
df.to_csv("УчебныеПланыИТМО.csv", index=False, encoding="utf-8-sig")
print("CSV успешно создан!")


# ========================
# 2️⃣ Парсинг страниц сайтов
# ========================
def fetch_site_text(url):
    response = requests.get(url)
    if response.status_code != 200:
        print(f"Ошибка при загрузке страницы: {url}")
        return ""
    soup = BeautifulSoup(response.text, 'html.parser')
    texts = []
    for tag in soup.find_all(['h1', 'h2', 'h3', 'p', 'li']):
        text = tag.get_text(separator=" ", strip=True)
        if text:
            texts.append(text)
    return " ".join(texts)


url_ai = "https://abit.itmo.ru/program/master/ai"
url_ai_product = "https://abit.itmo.ru/program/master/ai_product"

site_texts_raw = {
    "Искусственный интеллект": fetch_site_text(url_ai).lower(),
    "Управление ИИ-продуктами": fetch_site_text(url_ai_product).lower()
}


# ========================
# 3️⃣ Разделение текста на тематические разделы
# ========================
def split_into_sentences(text):
    sentences = re.split(r'\.\s+|\n', text)
    return [s.strip() for s in sentences if s.strip()]


# Категории
categories = {
    "карьера": ['карьера', 'работа', 'трудоустройство', 'вакансии', 'профессия', 'компании', 'лаборатории'],
    "учебный план": ['учебный план', 'дисциплины', 'выборные', 'обязательные', 'семестр'],
    "партнёры": ['партнеры', 'партнёры'],
    "отзывы": ['отзывы', 'выпускники', 'студенты'],
    "дополнительно": ['аккредитация', 'возможности', 'образовательная программа']
}

# Для каждой программы создаём словарь: category -> list of sentences
program_sentences = {}
for program, text in site_texts_raw.items():
    sentences = split_into_sentences(text)
    program_sentences[program] = {}
    for cat, keywords in categories.items():
        filtered = [s for s in sentences if any(k in s for k in keywords)]
        program_sentences[program][cat] = filtered

# ========================
# 4️⃣ Функция поиска ответа
# ========================
vectorizer = TfidfVectorizer()


def answer_question_advanced(program, question, top_n=3):
    question_lower = question.lower()

    # Определяем категорию вопроса
    if any(w in question_lower for w in ['кем', 'работать', 'профессия', 'карьера']):
        cat = 'карьера'
    elif any(w in question_lower for w in ['учебный план', 'дисциплины', 'выборные']):
        cat = 'учебный план'
    elif any(w in question_lower for w in ['партнер', 'партнёры']):
        cat = 'партнёры'
    elif any(w in question_lower for w in ['отзыв', 'выпускник', 'студент']):
        cat = 'отзывы'
    else:
        cat = 'дополнительно'

    sentences = program_sentences.get(program, {}).get(cat, [])
    if not sentences:
        return "Информация по этому вопросу на сайте не найдена."

    # TF-IDF и cosine similarity
    X = vectorizer.fit_transform(sentences + [question])
    question_vec = X[-1]
    sentences_vec = X[:-1]
    similarities = cosine_similarity(question_vec, sentences_vec).flatten()
    ranked_idx = similarities.argsort()[::-1]

    top_sentences = [sentences[i] for i in ranked_idx[:top_n] if similarities[i] > 0.1]

    if top_sentences:
        return "\n".join(top_sentences)
    else:
        return "К сожалению, ответ на этот вопрос не найден."


# ========================
# 5️⃣ Telegram-бот
# ========================
TOKEN = "8338163927:AAGlAqh6C1EtND_3kQpmkuOCvVwNmtq4hMQ"
user_state = {}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я помогу тебе разобраться в магистратурах ИТМО.\n"
        "Выбери программу:\n"
        "- Искусственный интеллект\n"
        "- Управление ИИ-продуктами"
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    text = update.message.text.strip().lower()

    # Шаг 1: выбор программы
    if chat_id not in user_state or user_state[chat_id].get('program') is None:
        if 'искусственный интеллект' in text:
            user_state[chat_id] = {'program': 'Искусственный интеллект'}
        elif 'управление ии-продуктами' in text:
            user_state[chat_id] = {'program': 'Управление ИИ-продуктами'}
        else:
            await update.message.reply_text("Пожалуйста, выбери программу корректно.")
            return
        await update.message.reply_text(
            f"Вы выбрали программу: {user_state[chat_id]['program']}.\n"
            "Теперь введи номер семестра, чтобы увидеть список дисциплин."
        )
        return

    # Шаг 2: выбор семестра
    if text.isdigit():
        sem = text
        program = user_state[chat_id]['program']
        courses = df[(df['Программа'] == program) & (df['Семестр'] == sem)]
        if not courses.empty:
            reply = f"Дисциплины семестра {sem} ({program}):\n" + "\n".join(courses['Дисциплина'].tolist())
        else:
            reply = f"Для семестра {sem} в программе {program} дисциплины не найдены."
        await update.message.reply_text(reply)
        await update.message.reply_text(
            "Если хочешь рекомендации по выборным дисциплинам, напиши свой бэкграунд: "
            "например, 'Python', 'C++', 'Математика' и т.д.\n"
            "Или задай вопрос по программе."
        )
        user_state[chat_id]['semester'] = sem
        return

    # Шаг 3: рекомендации по выборным дисциплинам
    if chat_id in user_state and 'semester' in user_state[chat_id]:
        program = user_state[chat_id]['program']
        sem = user_state[chat_id]['semester']
        background = text.lower()

        courses = df[(df['Программа'] == program) & (df['Семестр'] == sem)]
        recommended = []
        for d in courses['Дисциплина']:
            d_lower = d.lower()
            if 'python' in background and 'python' in d_lower:
                recommended.append(d)
            elif 'c++' in background and 'c++' in d_lower:
                recommended.append(d)
            elif 'математика' in background and ('математик' in d_lower or 'статистика' in d_lower):
                recommended.append(d)

        if recommended:
            reply = "Рекомендованные дисциплины для тебя:\n" + "\n".join(recommended)
        else:
            # Шаг 4: поиск ответа на вопрос по сайту
            reply = answer_question_advanced(program, background)

        await update.message.reply_text(reply)
        return

    await update.message.reply_text("Пожалуйста, следуй инструкциям: выбери программу и семестр.")


# ========================
# Запуск бота
# ========================
app = ApplicationBuilder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
app.run_polling()
