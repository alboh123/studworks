import time
import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

# Конфигурация
BASE_URL = "http://127.0.0.1:5000"
WAIT_TIME = 15  # Увеличил время ожидания для надежности

@pytest.fixture(scope="module")
def driver():
    """Инициализация драйвера Chrome"""
    options = webdriver.ChromeOptions()
    # options.add_argument("--headless") # Раскомментировать для запуска без окна браузера
    options.add_argument("--window-size=1920,1080")
    
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.implicitly_wait(5)
    yield driver
    driver.quit()

def login(driver, username, password):
    """Вспомогательная функция для входа"""
    driver.get(f"{BASE_URL}/login")
    
    # Ждем появления полей ввода
    WebDriverWait(driver, WAIT_TIME).until(
        EC.presence_of_element_located((By.NAME, "login"))
    )
    
    driver.find_element(By.NAME, "login").send_keys(username)
    driver.find_element(By.NAME, "password").send_keys(password)
    
    # Ищем кнопку по классам, так как type="submit" может отсутствовать явно в шаблоне
    btn = WebDriverWait(driver, WAIT_TIME).until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "button.btn-primary.btn-block"))
    )
    btn.click()
    
    # Ожидаем появления элемента, характерного для авторизованного пользователя (баланс в сайдбаре)
    WebDriverWait(driver, WAIT_TIME).until(
        EC.presence_of_element_located((By.CLASS_NAME, "side-bal"))
    )

class TestCustomerAuth:
    def test_login_customer_success(self, driver):
        """Тест успешного входа заказчика"""
        login(driver, "student", "student123")
        assert "Заказчик" in driver.page_source
        # Проверка наличия кнопки создания новой заявки
        assert "Новая заявка" in driver.page_source

    def test_access_customer_pages(self, driver):
        """Проверка доступа к страницам заказчика"""
        # Переход на страницу финансов
        driver.find_element(By.LINK_TEXT, "Счета и операции").click()
        WebDriverWait(driver, WAIT_TIME).until(EC.url_contains("/finance"))
        assert "Финансы" in driver.page_source
        
        # Переход на страницу пополнения
        driver.find_element(By.LINK_TEXT, "Пополнить").click()
        WebDriverWait(driver, WAIT_TIME).until(EC.url_contains("/topup"))
        assert "Пополнение баланса" in driver.page_source

class TestCustomerOrderFlow:
    def test_create_new_order(self, driver):
        """Сценарий: Заказчик создает новую заявку"""
        # 1. Вход
        login(driver, "student", "student123")
        
        # 2. Переход к созданию заявки
        link = WebDriverWait(driver, WAIT_TIME).until(
            EC.element_to_be_clickable((By.LINK_TEXT, "Новая заявка"))
        )
        link.click()
        
        WebDriverWait(driver, WAIT_TIME).until(EC.url_contains("/order/new"))
        
        # 3. Заполнение формы
        driver.find_element(By.NAME, "title").send_keys("Автотест: Курсовая по Python")
        
        # Выбор типа работы
        select_work_type = driver.find_element(By.NAME, "work_type")
        for option in select_work_type.find_elements(By.TAG_NAME, 'option'):
            if option.text == "Курсовая работа":
                option.click()
                break
        
        driver.find_element(By.NAME, "subject").send_keys("Программирование")
        driver.find_element(By.NAME, "description").send_keys("Написать курсовую работу с примерами кода.")
        driver.find_element(By.NAME, "budget").send_keys("5000")
        
        # 4. Отправка формы
        submit_btn = driver.find_element(By.CSS_SELECTOR, "button.btn-primary.btn-block")
        submit_btn.click()
        
        # 5. Проверка успешного создания (переадресация на страницу заказа)
        WebDriverWait(driver, WAIT_TIME).until(EC.url_contains("/order/"))
        assert "Автотест: Курсовая по Python" in driver.page_source
        assert "Сбор ставок" in driver.page_source 

    def test_topup_balance_demo(self, driver):
        """Сценарий: Пополнение баланса в демо-режиме"""
        login(driver, "student", "student123")
        
        # Переход на страницу пополнения
        driver.find_element(By.LINK_TEXT, "Пополнить").click()
        WebDriverWait(driver, WAIT_TIME).until(EC.url_contains("/topup"))
        
        # Ввод суммы
        amount_input = driver.find_element(By.NAME, "amount")
        amount_input.clear()
        amount_input.send_keys("1000")
        
        # Нажатие кнопки пополнения (демо)
        btn = driver.find_element(By.CSS_SELECTOR, "button.btn-ok.btn-block")
        btn.click()
        
        # Проверка переадресации на финансы и появления уведомления
        WebDriverWait(driver, WAIT_TIME).until(EC.url_contains("/finance"))
        assert "Баланс пополнен" in driver.page_source or "1000" in driver.page_source

    def test_view_bids_on_order(self, driver):
        """Сценарий: Просмотр ставок по созданной заявке"""
        login(driver, "student", "student123")
        
        # Находим последнюю созданную заявку (обычно первая в списке или через поиск)
        # Для надежности перейдем на главную и кликнем по первой ссылке заявки
        driver.get(f"{BASE_URL}/")
        WebDriverWait(driver, WAIT_TIME).until(EC.presence_of_element_located((By.CLASS_NAME, "row-link")))
        
        # Кликаем по первой ссылке в списке заявок
        first_order_link = driver.find_element(By.CSS_SELECTOR, ".row-link")
        order_url = first_order_link.get_attribute("href")
        first_order_link.click()
        
        # Ждем загрузки страницы заказа
        WebDriverWait(driver, WAIT_TIME).until(EC.presence_of_element_located((By.ID, "tab-bids")))
        
        # Переходим во вкладку ставок
        bids_tab = driver.find_element(By.CSS_SELECTOR, "button[data-tab='bids']")
        bids_tab.click()
        
        # Проверяем, что вкладка активна и есть таблица или сообщение о ставках
        WebDriverWait(driver, WAIT_TIME).until(
            EC.visibility_of_element_located((By.ID, "tab-bids"))
        )
        # В коде есть генерация фейковых ставок, поэтому они должны быть
        assert "Ставки" in driver.page_source

if __name__ == "__main__":
    pytest.main(["-v", "test_studworks.py"])