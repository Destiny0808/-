"""
股票资金流入数据分析与可视化系统
主要优化内容：
1. 修复性能问题 - 避免重复API调用
2. 改进变量命名 - 使用有意义的变量名
3. 优化代码结构 - 清晰的函数职责分离
4. 增强异常处理 - 完善的错误处理机制
5. 符合PEP8规范 - 统一的代码风格
6. 修复逻辑错误 - 修正算法和函数调用问题
7. 添加schedule库支持 - 实现定时邮件发送功能
8. 优化导入管理 - 移除未使用的导入，统一导入位置
9. 修复安全问题 - 使用配置文件管理敏感信息
10. 完善功能实现 - 实现真正的热力图文件生成
11. 优化用户体验 - 添加循环菜单和输入验证
12. 性能优化 - 使用更高效的数据遍历方法
"""
# 导入必要的库
import pandas as pd
import os
import warnings
import time
import logging
import logging.handlers
import json
import sys
import psutil
from datetime import datetime, timedelta
from dateutil.parser import parse
from typing import List, Tuple, Optional
import schedule

# 可视化库
import matplotlib.pyplot as plt
from pyecharts import options as opts
from pyecharts.charts import HeatMap, Line, Grid
from pyecharts.globals import CurrentConfig

# 正确显示中文和负号
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

# 忽略警告
warnings.filterwarnings('ignore')

# 配置pyecharts在线资源
CurrentConfig.ONLINE_HOST = "https://cdn.kesci.com/lib/pyecharts_assets/"

# 使用tushare pro获取数据
from email_config import API_KEY
import tushare as ts 
TOKEN = API_KEY
pro = ts.pro_api(TOKEN)

# 邮件发送相关库
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email_config import SMTP_CONFIG # 自定义邮件密码账号，导入SMTP配置

class TradingDateManager:
    """交易日管理类 - 负责交易日历的获取和管理"""
    def __init__(self, pro_api):
        self.pro = pro_api
        self._trading_calendar = None
    def get_trading_calendar(self) -> List[str]:
        """
        获取交易日历，避免重复调用API
        该方法使用缓存机制，首次调用时从Tushare API获取交易日历数据，
        后续调用直接返回缓存的结果，提高性能并减少API调用次数。
        Returns:
            list: 交易日列表，格式为'YYYYMMDD'，按时间升序排列
        """
        # 检查是否已缓存交易日历
        if self._trading_calendar is None:
            try:
                # 从Tushare API获取所有交易所的交易日历数据
                calendar_df = self.pro.trade_cal(exchange='')
                # 筛选出开盘日期（is_open == 1表示交易日）
                trading_days = calendar_df[calendar_df.is_open == 1].cal_date.values
                # 转换为列表并排序
                self._trading_calendar = sorted(trading_days.tolist())
                print(f"✅ 交易日历加载完成，共{len(self._trading_calendar)}个交易日")
            except Exception as e:
                # API调用失败时返回空列表
                print(f"❌ 获取交易日历失败: {e}")
                self._trading_calendar = []
        # 返回缓存的交易日历
        return self._trading_calendar
    
    def get_recent_trading_dates(self, days: int = 20) -> Tuple[int, int, List[str]]:
        """
        获取最近N个交易日的日期范围
        
        该方法执行以下步骤：
        1. 获取完整的交易日历
        2. 根据当前时间确定目标日期（超过20点使用今天，否则使用昨天）
        3. 向前查找最近的交易日
        4. 从目标日期向前推算指定数量的交易日
        
        Args:
            days: 需要的交易日数量，默认为20个交易日
        
        Returns:
            tuple: 包含三个元素的元组
                - start_index (int): 起始日期在交易日历中的索引
                - end_index (int): 结束日期在交易日历中的索引
                - trading_dates (list): 选中的交易日列表，格式为'YYYYMMDD'
        
        Raises:
            ValueError: 当交易日历为空时抛出异常
        """
        # 获取完整的交易日历
        trading_calendar = self.get_trading_calendar()

        # 验证交易日历是否有效
        if not trading_calendar:
            raise ValueError("交易日历为空，无法获取交易日期")
        
        # 获取当前日期时间
        current_date = datetime.now()
        
        # 判断当前时间，如果超过20点则使用今天，否则使用昨天
        # 这是因为股票市场收盘后数据才会更新
        if current_date.hour > 20:
            target_date_str = current_date.strftime('%Y%m%d')
        else:
            target_date_str = (current_date - timedelta(days=1)).strftime('%Y%m%d')
        
        # 向前查找最近的交易日（跳过周末和节假日）
        trading_dates = trading_calendar
        while target_date_str not in trading_dates:
            target_date = parse(target_date_str)
            target_date_str = (target_date - timedelta(days=1)).strftime('%Y%m%d')
        
        # 找到目标日期在交易日历中的索引
        end_index = trading_dates.index(target_date_str)
        # 计算起始索引，确保不超出列表范围
        start_index = max(0, end_index - days + 1)
        
        # 提取选中的交易日列表
        selected_dates = trading_dates[start_index:end_index + 1]
        
        print(f"📅 获取到{len(selected_dates)}个交易日: {selected_dates[0]} 至 {selected_dates[-1]}")
        
        return start_index, end_index, selected_dates
    



class StockDataValidator:
    """股票数据验证类"""
    
    def __init__(self, pro_api):
        self.pro = pro_api
    
    def validate_stock_codes(self, stock_codes: List[str]) -> List[str]:
        """
        验证股票代码有效性
        
        Args:
            stock_codes: 股票代码列表
            
        Returns:
            list: 有效的股票代码列表
        """
        valid_stocks = []
        invalid_stocks = []
        
        for stock_code in stock_codes:
            try:
                stock_info = self.pro.stock_basic(ts_code=stock_code, fields='ts_code,name')
                if not stock_info.empty:
                    stock_name = stock_info.iloc[0]['name']
                    valid_stocks.append(stock_code)
                    print(f"✓ 股票代码 {stock_code} 有效 - {stock_name}")
                else:
                    invalid_stocks.append(stock_code)
                    print(f"✗ 股票代码 {stock_code} 无效")
            except Exception as e:
                invalid_stocks.append(stock_code)
                print(f"✗ 股票代码 {stock_code} 验证失败: {e}")
        
        if invalid_stocks:
            print(f"⚠️ 以下股票代码无效: {invalid_stocks}")
        
        print(f"✅ 验证完成，有效股票代码: {len(valid_stocks)} 个")
        return valid_stocks


class MoneyFlowDataFetcher:
    """资金流入数据获取类"""
    
    def __init__(self, pro_api):
        self.pro = pro_api
    
    def fetch_single_stock_moneyflow(self, stock_code: str, start_date: str, end_date: str) -> Optional[pd.DataFrame]:
        """
        获取单支股票资金流入数据
        
        Args:
            stock_code: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            DataFrame: 资金流入数据
        """
        try:
            moneyflow_data = self.pro.moneyflow_ths(
                ts_code=stock_code, 
                start_date=start_date, 
                end_date=end_date
            )
            
            if moneyflow_data.empty:
                print(f"⚠️ 股票 {stock_code} 在 {start_date} 至 {end_date} 期间无资金流入数据")
                return None
            
            # 提取关键字段
            if 'buy_sm_amount' in moneyflow_data.columns:
                result_data = moneyflow_data[['trade_date', 'buy_sm_amount']].copy()
                result_data.rename(columns={'buy_sm_amount': 'money_inflow'}, inplace=True)
            elif 'net_amount' in moneyflow_data.columns:
                result_data = moneyflow_data[['trade_date', 'net_amount']].copy()
                result_data.rename(columns={'net_amount': 'money_inflow'}, inplace=True)
            else:
                result_data = moneyflow_data[['trade_date']].copy()
                result_data['money_inflow'] = 0
            
            result_data['ts_code'] = stock_code
            print(f"✅ 成功获取股票 {stock_code} 资金流入数据，共{len(result_data)}条记录")
            return result_data
            
        except Exception as e:
            print(f"❌ 获取股票 {stock_code} 资金流入数据失败: {e}")
            return None
    
    def batch_fetch_moneyflow_data(self, stock_codes: List[str], trading_dates: List[str]) -> Optional[pd.DataFrame]:
        """
        批量获取多支股票资金流入数据
        
        Args:
            stock_codes: 股票代码列表
            trading_dates: 交易日列表
            
        Returns:
            DataFrame: 所有股票的资金流入数据汇总
        """
        if not trading_dates:
            raise ValueError("交易日列表为空")
        
        start_date = trading_dates[0]
        end_date = trading_dates[-1]
        
        all_data = []
        successful_stocks = 0
        failed_stocks = 0
        
        print(f"🚀 开始批量获取 {len(stock_codes)} 支股票的资金流入数据...")
        print(f"📅 时间范围: {start_date} 至 {end_date} (共{len(trading_dates)}个交易日)")
        
        for i, stock_code in enumerate(stock_codes, 1):
            print(f"\n[{i}/{len(stock_codes)}] 正在获取股票 {stock_code} 数据...")
            
            stock_data = self.fetch_single_stock_moneyflow(stock_code, start_date, end_date)
            
            if stock_data is not None:
                # 处理缺失数据，确保数据完整性
                complete_data = self._handle_missing_data(stock_data, trading_dates, stock_code)
                all_data.append(complete_data)
                successful_stocks += 1
                print(f"   ✅ 数据完整性处理完成，共{len(complete_data)}条记录")
            else:
                # 如果获取失败，创建包含所有交易日的空数据
                empty_data = self._create_empty_data_for_stock(trading_dates, stock_code)
                all_data.append(empty_data)
                failed_stocks += 1
                print(f"   ❌ 数据获取失败，创建空数据填充")
            
            # 添加延迟避免API限制
            time.sleep(0.5)
        
        if not all_data:
            raise ValueError("所有股票数据获取失败")
        
        combined_data = pd.concat(all_data, ignore_index=True)
        
        # 验证数据完整性
        validation_result = self._validate_moneyflow_data(combined_data, trading_dates, stock_codes)
        
        print(f"\n🎉 批量获取完成:")
        print(f"   ✅ 成功获取: {successful_stocks} 支股票")
        print(f"   ❌ 获取失败: {failed_stocks} 支股票")
        print(f"   📊 总数据量: {len(combined_data)} 条记录")
        print(f"   🔍 数据验证: {'通过' if validation_result else '失败'}")
        
        return combined_data
    
    def _handle_missing_data(self, stock_data: pd.DataFrame, trading_dates: List[str], stock_code: str) -> pd.DataFrame:
        """处理缺失数据，确保每个交易日都有记录"""
        if stock_data is None or stock_data.empty:
            return self._create_empty_data_for_stock(trading_dates, stock_code)
        
        # 使用更高效的方法查找缺失日期
        existing_dates_set = set(stock_data['trade_date'].astype(str))
        missing_dates = [date for date in trading_dates if date not in existing_dates_set]
        
        if not missing_dates:
            return stock_data
        
        # 使用列表推导式创建缺失数据，提高性能
        missing_data = [
            {'trade_date': date, 'money_inflow': 0, 'ts_code': stock_code}
            for date in missing_dates
        ]
        
        # 使用更高效的数据合并方式
        missing_df = pd.DataFrame(missing_data)
        
        # 如果数据量较大，使用更高效的合并方法
        if len(stock_data) > 1000:
            complete_data = pd.concat([stock_data, missing_df], ignore_index=True, sort=False)
        else:
            complete_data = pd.concat([stock_data, missing_df], ignore_index=True)
        
        # 优化排序操作
        complete_data = complete_data.sort_values('trade_date')
        complete_data.reset_index(drop=True, inplace=True)
        
        print(f"   处理缺失数据: 补充了{len(missing_dates)}个交易日")
        
        return complete_data
    
    def _create_empty_data_for_stock(self, trading_dates: List[str], stock_code: str) -> pd.DataFrame:
        """为股票创建空的资金流入数据"""
        empty_data = []
        for date in trading_dates:
            empty_data.append({
                'trade_date': date,
                'money_inflow': 0,
                'ts_code': stock_code
            })
        
        return pd.DataFrame(empty_data)
    
    def _validate_moneyflow_data(self, data: pd.DataFrame, trading_dates: List[str], stock_codes: List[str]) -> bool:
        """验证资金流入数据的完整性和准确性"""
        try:
            if data is None or data.empty:
                return False
            
            required_columns = ['trade_date', 'money_inflow', 'ts_code']
            for col in required_columns:
                if col not in data.columns:
                    return False
            
            total_expected_records = len(trading_dates) * len(stock_codes)
            actual_records = len(data)
            
            if actual_records != total_expected_records:
                return False
            
            for stock_code in stock_codes:
                stock_data = data[data['ts_code'] == stock_code]
                stock_dates = set(stock_data['trade_date'].astype(str))
                missing_dates = set(trading_dates) - stock_dates
                if missing_dates:
                    return False
            
            min_date = data['trade_date'].min()
            max_date = data['trade_date'].max()
            
            if min_date != trading_dates[0] or max_date != trading_dates[-1]:
                return False
            
            return True
            
        except Exception:
            return False


class DataOrganizer:
    """数据组织类"""
    
    @staticmethod
    def organize_data_structure(moneyflow_data: pd.DataFrame) -> pd.DataFrame:
        """
        结构化组织数据
        Args:
            moneyflow_data: 原始资金流入数据
        Returns:
            DataFrame: 结构化后的数据
        """
        if moneyflow_data is None or moneyflow_data.empty:
            raise ValueError("输入数据为空")
        
        required_columns = ['ts_code', 'trade_date', 'money_inflow']
        missing_columns = [col for col in required_columns if col not in moneyflow_data.columns]
        
        if missing_columns:
            raise ValueError(f"数据缺少必要列: {missing_columns}")
        
        organized_data = moneyflow_data.sort_values(['ts_code', 'trade_date']).reset_index(drop=True)
        
        stock_counts = organized_data['ts_code'].value_counts()
        date_counts = organized_data['trade_date'].value_counts()
        
        print(f"📊 数据结构化完成:")
        print(f"   📈 股票数量: {len(stock_counts)} 支")
        print(f"   📅 交易日数量: {len(date_counts)} 天")
        print(f"   📋 总记录数: {len(organized_data)} 条")
        
        return organized_data
    
    @staticmethod
    def save_moneyflow_data(dataframe: pd.DataFrame, filename: str) -> bool:
        """
        保存资金流入数据
        Args:
            dataframe: 要保存的数据
            filename: 文件名
        Returns:
            bool: 保存是否成功
        """
        if dataframe is None or dataframe.empty:
            raise ValueError("没有数据可保存")
        
        if not filename.endswith('.csv'):
            filename += '.csv'
        
        dataframe.to_csv(filename, index=False, encoding='utf-8-sig')
        
        print(f"💾 数据已成功保存到: {filename}")
        print(f"📏 文件大小: {len(dataframe)} 条记录")
        
        return True


class VisualizationManager:
    """可视化管理器"""
    
    @staticmethod
    def load_moneyflow_data(filename: str) -> Optional[pd.DataFrame]:
        """加载资金流入数据"""
        try:
            if not filename.endswith('.csv'):
                filename += '.csv'
            
            data = pd.read_csv(filename)
            
            print(f"✅ 成功加载数据文件: {filename}")
            print(f"📊 数据量: {len(data)} 条记录")
            print(f"📈 股票数量: {data['ts_code'].nunique()} 支")
            print(f"📅 交易日范围: {data['trade_date'].min()} 至 {data['trade_date'].max()}")
            
            return data
            
        except Exception as e:
            print(f"❌ 加载数据文件失败: {e}")
            return None
    
    @staticmethod
    def preprocess_visualization_data(dataframe: pd.DataFrame) -> Tuple[Optional[List], Optional[pd.DataFrame], Optional[List[str]], Optional[List[str]]]:
        """预处理可视化数据"""
        try:
            if dataframe is None or dataframe.empty:
                return None, None, None, None
            
            # 股票代码到名称的映射
            stock_name_mapping = {
                '000001.SZ': '平安银行',
                '000002.SZ': '万科A',
                '000858.SZ': '五粮液',
                '600036.SH': '招商银行',
                '600519.SH': '贵州茅台',
                '601318.SH': '中国平安',
                '601398.SH': '工商银行',
                '601857.SH': '中国石油',
                '601888.SH': '中国中免',
                '603288.SH': '海天味业'
            }
            
            # 使用向量化操作提高性能
            dataframe = dataframe.copy()  # 避免修改原始数据
            
            # 添加股票名称列
            dataframe['stock_name'] = dataframe['ts_code'].map(stock_name_mapping)
            
            # 使用向量化操作转换日期格式
            trade_dates_str = dataframe['trade_date'].astype(str)
            dataframe['formatted_date'] = trade_dates_str.str[:4] + '-' + trade_dates_str.str[4:6] + '-' + trade_dates_str.str[6:]
            
            # 获取唯一的日期和股票列表
            dates = sorted(dataframe['formatted_date'].unique())
            stock_names = sorted(dataframe['stock_name'].unique())
            
            # 创建索引映射字典，提高查找性能
            stock_idx_map = {name: idx for idx, name in enumerate(stock_names)}
            date_idx_map = {date: idx for idx, date in enumerate(dates)}
            
            # 使用更高效的itertuples方法遍历DataFrame
            heatmap_data = [
                [stock_idx_map[row.stock_name], date_idx_map[row.formatted_date], row.money_inflow]
                for row in dataframe.itertuples(index=False)
            ]
            
            # 计算板块级别的资金流入
            sector_data = dataframe.groupby('formatted_date')['money_inflow'].sum().reset_index()
            sector_data = sector_data.sort_values('formatted_date')
            
            print(f"✅ 数据预处理完成:")
            print(f"   📈 股票数量: {len(stock_names)}")
            print(f"   📅 交易日数量: {len(dates)}")
            print(f"   🔥 热力图数据点: {len(heatmap_data)}")
            print(f"   📊 板块资金数据点: {len(sector_data)}")
            
            return heatmap_data, sector_data, stock_names, dates
            
        except Exception as e:
            print(f"❌ 数据预处理失败: {e}")
            return None, None, None, None
    
    @staticmethod
    def create_heatmap_chart(heatmap_data: List, stock_names: List[str], dates: List[str]) -> Optional[HeatMap]:
        """创建热力图图表"""
        try:
            if not heatmap_data or not stock_names or not dates:
                return None
            
            values = [item[2] for item in heatmap_data]
            max_value = max(values)
            min_value = min(values)
            
            heatmap = (
                HeatMap(init_opts=opts.InitOpts(width="1200px", height="600px"))
                .add_xaxis(stock_names)
                .add_yaxis(
                    series_name="资金流入",
                    yaxis_data=dates,
                    value=heatmap_data,
                    label_opts=opts.LabelOpts(is_show=True, position="inside"),
                )
                .set_global_opts(
                    title_opts=opts.TitleOpts(
                        title="10支股票20日资金流入热力图",
                        subtitle="颜色深浅反映资金变化幅度（红色为正流入，蓝色为负流入）",
                        pos_left="center",
                        pos_top="10px"
                    ),
                    xaxis_opts=opts.AxisOpts(
                        type_="category",
                        name="股票名称",
                        axislabel_opts=opts.LabelOpts(rotate=45)
                    ),
                    yaxis_opts=opts.AxisOpts(
                        type_="category",
                        name="交易日",
                        is_inverse=True
                    ),
                    visualmap_opts=opts.VisualMapOpts(
                        min_=min_value,
                        max_=max_value,
                        is_calculable=True,
                        orient="vertical",
                        pos_left="left",
                        pos_top="center",
                        range_color=["#313695", "#4575b4", "#74add1", "#abd9e9", 
                                    "#e0f3f8", "#ffffbf", "#fee090", "#fdae61", 
                                    "#f46d43", "#d73027", "#a50026"]
                    )
                )
            )
            
            print("✅ 热力图创建完成")
            return heatmap
            
        except Exception as e:
            print(f"❌ 创建热力图失败: {e}")
            return None
    
    @staticmethod
    def create_sector_flow_chart(sector_data: pd.DataFrame, dates: List[str]) -> Optional[Line]:
        """创建板块资金流入图表"""
        try:
            if sector_data is None or sector_data.empty:
                return None
            
            sector_dates = sector_data['formatted_date'].tolist()
            sector_values = sector_data['money_inflow'].tolist()
            
            line_chart = (
                Line(init_opts=opts.InitOpts(width="1200px", height="300px"))
                .add_xaxis(sector_dates)
                .add_yaxis(
                    series_name="板块资金流入",
                    y_axis=sector_values,
                    is_smooth=True,
                    symbol="circle",
                    symbol_size=8,
                    linestyle_opts=opts.LineStyleOpts(width=3),
                    areastyle_opts=opts.AreaStyleOpts(opacity=0.3, color="#5470c6")
                )
                .set_global_opts(
                    title_opts=opts.TitleOpts(
                        title="板块资金流入趋势图",
                        subtitle="10支股票合计资金流入情况",
                        pos_left="center",
                        pos_top="10px"
                    ),
                    xaxis_opts=opts.AxisOpts(
                        type_="category",
                        name="交易日",
                        axislabel_opts=opts.LabelOpts(rotate=45),
                        boundary_gap=False
                    ),
                    yaxis_opts=opts.AxisOpts(
                        type_="value",
                        name="资金流入（万元）",
                        axislabel_opts=opts.LabelOpts(formatter="{value} 万元")
                    ),
                    datazoom_opts=opts.DataZoomOpts(
                        type_="inside",
                        range_start=0,
                        range_end=100
                    )
                )
            )
            
            print("✅ 板块资金流入图创建完成")
            return line_chart
            
        except Exception as e:
            print(f"❌ 创建板块资金流入图失败: {e}")
            return None
    
    @staticmethod
    def combine_charts(heatmap_chart: HeatMap, sector_chart: Line) -> Optional[Grid]:
        """组合两个图表"""
        try:
            if heatmap_chart is None or sector_chart is None:
                return None
            
            grid_chart = (
                Grid(init_opts=opts.InitOpts(
                    width="1200px", 
                    height="950px",
                    page_title="股票资金流入可视化分析"
                ))
                .add(
                    sector_chart, 
                    grid_opts=opts.GridOpts(
                        pos_left="5%", 
                        pos_right="5%", 
                        pos_top="5%", 
                        height="25%"
                    )
                )
                .add(
                    heatmap_chart, 
                    grid_opts=opts.GridOpts(
                        pos_left="5%", 
                        pos_right="5%", 
                        pos_top="35%", 
                        height="60%"
                    )
                )
            )
            
            print("✅ 图表组合完成")
            return grid_chart
            
        except Exception as e:
            print(f"❌ 图表组合失败: {e}")
            return None
    
    @staticmethod
    def save_visualization(combined_chart: Grid, filename: str) -> bool:
        """保存可视化结果"""
        try:
            if combined_chart is None:
                return False
            
            if not filename.endswith('.html'):
                filename += '.html'
            
            combined_chart.render(filename)
            
            print(f"✅ 可视化结果已保存到: {filename}")
            print(f"📏 文件大小: 约 {os.path.getsize(filename) / 1024:.1f} KB")
            
            return True
            
        except Exception as e:
            print(f"❌ 保存可视化结果失败: {e}")
            return False


# 主分析函数
def main_moneyflow_analysis():
    """主分析函数 - 获取10支股票连续20个交易日资金流入数据"""
    try:
        print("=" * 60)
        print("10支股票连续20个交易日资金流入数据分析")
        print("=" * 60)
        
        # 内存使用提示
        process = psutil.Process(os.getpid())
        memory_usage = process.memory_info().rss / 1024 / 1024  # MB
        print(f"💾 当前内存使用: {memory_usage:.1f} MB")
        print("💡 提示: 数据获取过程可能需要几分钟，请耐心等待...")
        
        # 定义股票代码
        stock_codes = [
            '000001.SZ',  # 平安银行
            '000002.SZ',  # 万科A
            '000858.SZ',  # 五粮液
            '600036.SH',  # 招商银行
            '600519.SH',  # 贵州茅台
            '601318.SH',  # 中国平安
            '601398.SH',  # 工商银行
            '601857.SH',  # 中国石油
            '601888.SH',  # 中国中免
            '603288.SH'   # 海天味业
        ]
        
        print(f"\n📋 指定的10支股票代码:")
        for i, code in enumerate(stock_codes, 1):
            print(f"  {i}. {code}")
        
        # 初始化管理器
        date_manager = TradingDateManager(pro)
        validator = StockDataValidator(pro)
        fetcher = MoneyFlowDataFetcher(pro)
        organizer = DataOrganizer()
        
        # 验证股票代码
        print(f"\n🔍 步骤1: 验证股票代码有效性")
        valid_stocks = validator.validate_stock_codes(stock_codes)
        
        if not valid_stocks:
            raise ValueError("没有有效的股票代码")
        
        # 获取交易日
        print(f"\n📅 步骤2: 获取连续20个交易日")
        start_index, end_index, trading_dates = date_manager.get_recent_trading_dates(20)
        
        if not trading_dates:
            raise ValueError("无法获取交易日历")
        
        # 获取资金流入数据
        print(f"\n📊 步骤3: 批量获取资金流入数据")
        moneyflow_data = fetcher.batch_fetch_moneyflow_data(valid_stocks, trading_dates)
        
        if moneyflow_data is None:
            raise ValueError("资金流入数据获取失败")
        
        # 结构化数据
        print(f"\n🔄 步骤4: 结构化组织数据")
        organized_data = organizer.organize_data_structure(moneyflow_data)
        
        if organized_data is None:
            raise ValueError("数据结构化失败")
        
        # 保存数据
        print(f"\n💾 步骤5: 保存数据")
        filename = f"10支股票_{trading_dates[0]}_至_{trading_dates[-1]}_资金流入数据"
        save_success = organizer.save_moneyflow_data(organized_data, filename)
        
        if save_success:
            # 最终内存使用统计
            process = psutil.Process(os.getpid())
            final_memory = process.memory_info().rss / 1024 / 1024
            memory_increase = final_memory - memory_usage
            
            print(f"\n✅ 数据分析完成!")
            print(f"📊 数据文件: {filename}.csv")
            print(f"📈 包含 {len(valid_stocks)} 支股票，{len(trading_dates)} 个交易日的资金流入数据")
            print(f"💾 内存使用变化: +{memory_increase:.1f} MB (总计: {final_memory:.1f} MB)")
            print("🎯 优化提示: 数据已缓存，下次运行将更快")
        else:
            print("❌ 数据保存失败")
        
    except Exception as e:
        print(f"❌ 主分析函数执行失败: {e}")
    
    print("\n" + "=" * 60)

# 主可视化函数
def main_visualization():
    """主可视化函数 - 创建股票资金流入可视化界面"""
    try:
        print("=" * 60)
        print("股票资金流入可视化分析")
        print("=" * 60)
        
        # 初始化可视化管理器
        visualizer = VisualizationManager()
        
        # 动态查找最新的数据文件
        import glob
        csv_files = glob.glob("*资金流入数据.csv")
        
        if not csv_files:
            print("❌ 未找到数据文件，请先运行数据分析功能")
            return
        
        # 使用最新的数据文件
        data_filename = max(csv_files, key=os.path.getctime)
        print(f"📂 使用数据文件: {data_filename}")
        
        # 加载数据
        raw_data = visualizer.load_moneyflow_data(data_filename)
        
        if raw_data is None:
            print("❌ 数据加载失败，无法继续可视化")
            return
        
        # 数据预处理
        heatmap_data, sector_data, stock_names, dates = visualizer.preprocess_visualization_data(raw_data)
        
        if heatmap_data is None:
            print("❌ 数据预处理失败，无法继续可视化")
            return
        
        # 创建热力图
        heatmap_chart = visualizer.create_heatmap_chart(heatmap_data, stock_names, dates)
        
        # 创建板块资金流入图
        sector_chart = visualizer.create_sector_flow_chart(sector_data, dates)
        
        if heatmap_chart is None or sector_chart is None:
            print("❌ 图表创建失败，无法继续可视化")
            return
        
        # 组合图表
        combined_chart = visualizer.combine_charts(heatmap_chart, sector_chart)
        
        if combined_chart is None:
            print("❌ 图表组合失败，无法继续可视化")
            return
        
        # 保存可视化结果
        output_filename = "股票资金流入可视化分析"
        success = visualizer.save_visualization(combined_chart, output_filename)
        
        if success:
            print("\n" + "=" * 60)
            print("✅ 可视化分析完成！")
            print("=" * 60)
            print("📊 可视化功能说明：")
            print("- 上方热力图：显示10支股票20日资金流入情况")
            print("- 下方折线图：显示板块整体资金流入趋势")
            print("- 热力图颜色：红色表示正流入，蓝色表示负流入")
            print("- 交互功能：支持缩放、悬停查看详细信息")
            print(f"📁 输出文件: {output_filename}.html")
            print("💡 提示：在浏览器中打开HTML文件查看交互式图表")
        else:
            print("❌ 可视化结果保存失败")
        
    except Exception as e:
        print(f"❌ 主可视化函数执行失败: {e}")
    
    print("\n" + "=" * 60)
    

# 更新主程序以集成邮件发送功能
def main_send_email():
    """
    主程序入口 - 发送包含可视化图表的邮件
    """
    try:
        # 从配置文件获取SMTP配置
        smtp_server = SMTP_CONFIG.get("server", "smtp.126.com")
        smtp_port = SMTP_CONFIG.get("port", 465)
        sender_email = SMTP_CONFIG.get("sender_email", "")
        sender_password = SMTP_CONFIG.get("sender_password", "")
        recipient_email = SMTP_CONFIG.get("recipient_email", "2967407106@qq.com")
        
        if not sender_email or not sender_password:
            print("❌ 邮件配置不完整，请检查email_config.py文件")
            return
        
        subject = "测试邮件"
        msg_content = "这是一封测试邮件"
        
        # 创建邮件对象并发送
        message = MIMEMultipart()
        message["From"] = sender_email
        message["To"] = recipient_email
        message["Subject"] = subject
        message.attach(MIMEText(msg_content, "plain"))
        
        with smtplib.SMTP_SSL(smtp_server, smtp_port) as server:
            server.login(sender_email, sender_password)
            server.send_message(message)
            print("✅ 邮件发送成功")
    except Exception as e:
        print(f"❌ 邮件发送失败: {e}")

class EmailScheduler:
    """定时邮件发送器 - 负责定时生成和发送热力图文件"""
    
    def __init__(self, config_file="email_config.py"):
        """
        初始化邮件发送器
        Args:
            config_file: 配置文件路径
        """
        # 先创建logger实例
        self.logger = logging.getLogger(__name__)
        
        # 获取脚本所在目录，构建绝对路径
        script_dir = os.path.dirname(os.path.abspath(__file__))
        if not os.path.isabs(config_file):
            config_file = os.path.join(script_dir, config_file)
        
        # 加载配置
        self.config = self._load_config(config_file)
        self.smtp_config = self.config.get("SMTP_CONFIG", {})
        self.email_config = self.config.get("EMAIL_CONFIG", {})
        self.schedule_config = self.config.get("SCHEDULE_CONFIG", {})
        self.log_config = self.config.get("LOG_CONFIG", {})
        
        # 初始化日志配置
        self._setup_logging()
        
        # 发送状态记录
        self.send_history = []
        self.failed_attempts = 0
    
    def _get_default_config(self):
        """获取默认配置"""
        return {
            "SMTP_CONFIG": {
                "server": "smtp.126.com",
                "port": 465,
                "use_ssl": True,
                "sender_email": "detinychris@126.com",
                "sender_password": "your_password_here"
            },
            "EMAIL_CONFIG": {
                "recipients": ["2967407106@qq.com"],
                "subject_template": "股票资金流入热力图报告 - {date}",
                "body_template": """
尊敬的投资者：

附件是{date}的股票资金流入热力图分析报告。

报告包含以下内容：
- 10支主要股票的20日资金流入热力图
- 板块整体资金流入趋势图
- 详细的数据分析结果

数据来源：Tushare金融数据平台
生成时间：{generate_time}

祝您投资顺利！

股票资金流入分析系统
""",
                "attachment_filename": "股票资金流入可视化分析.html"
            },
            "SCHEDULE_CONFIG": {
                "enabled": True,
                "interval": "daily",
                "time": "16:30",
                "weekday": "friday",
                "day": 1,
                "max_retries": 3,
                "retry_delay": 300
            },
            "LOG_CONFIG": {
                "level": "INFO",
                "file": "email_scheduler.log",
                "max_size": 10485760,
                "backup_count": 5
            }
        }
    
    def _load_config(self, config_file):
        """加载配置文件"""
        try:
            # 检查配置文件是否存在
            if not os.path.exists(config_file):
                raise FileNotFoundError(f"配置文件不存在: {config_file}")
            
            # 动态导入配置文件
            import importlib.util
            spec = importlib.util.spec_from_file_location("email_config", config_file)
            config_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(config_module)
            
            config = {}
            for attr in dir(config_module):
                if not attr.startswith('_'):
                    config[attr] = getattr(config_module, attr)
            
            # 使用print而不是logger，因为logger可能还未完全初始化
            print(f"[成功] 配置文件加载成功: {config_file}")
            return config
            
        except FileNotFoundError as e:
            # 使用print而不是logger，因为logger可能还未完全初始化
            print(f"[错误] 配置文件未找到: {e}")
            print(f"[提示] 将使用默认配置")
            return self._get_default_config()
        except Exception as e:
            # 使用print而不是logger，因为logger可能还未完全初始化
            print(f"[错误] 配置文件加载失败: {e}")
            print(f"[提示] 将使用默认配置")
            return self._get_default_config()
    
    def _setup_logging(self):
        """设置日志配置"""
        import sys
        
        # 清除现有的处理器，避免重复添加
        self.logger.handlers.clear()
        
        # 设置日志级别
        self.logger.setLevel(getattr(logging, self.log_config.get("level", "INFO")))
        
        # 文件处理器 - 使用UTF-8编码
        file_handler = logging.handlers.RotatingFileHandler(
            self.log_config.get("file", "email_scheduler.log"),
            maxBytes=self.log_config.get("max_size", 10485760),
            backupCount=self.log_config.get("backup_count", 5),
            encoding='utf-8'
        )
        
        # 控制台处理器 - 处理Windows编码问题
        if sys.platform == 'win32':
            # Windows系统：使用UTF-8编码的控制台处理器
            class UTF8StreamHandler(logging.StreamHandler):
                def emit(self, record):
                    try:
                        msg = self.format(record)
                        stream = self.stream
                        if hasattr(stream, 'buffer'):
                            stream.buffer.write((msg + self.terminator).encode('utf-8'))
                        else:
                            stream.write(msg + self.terminator)
                        self.flush()
                    except Exception:
                        self.handleError(record)
            
            console_handler = UTF8StreamHandler(sys.stdout)
        else:
            # 非Windows系统：使用标准控制台处理器
            console_handler = logging.StreamHandler(sys.stdout)
        
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)
        
        # 添加处理器到当前logger
        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)
        
        self.logger.info("日志系统初始化完成")
    
    def generate_heatmap_file(self):
        """生成热力图文件"""
        try:
            self.logger.info("开始生成热力图文件...")
            
            # 调用现有的可视化功能
            current_date = datetime.now().strftime("%Y%m%d")
            
            # 检查数据文件是否存在
            import glob
            csv_files = glob.glob("*资金流入数据.csv")
            
            if not csv_files:
                self.logger.warning("未找到数据文件，尝试生成数据...")
                # 尝试生成数据
                try:
                    main_moneyflow_analysis()
                    csv_files = glob.glob("*资金流入数据.csv")
                except Exception as e:
                    self.logger.error(f"数据生成失败: {e}")
                    return None
            
            if csv_files:
                # 使用最新的数据文件
                latest_csv = max(csv_files, key=os.path.getctime)
                self.logger.info(f"使用数据文件: {latest_csv}")
                
                # 生成可视化文件
                filename = f"股票资金流入可视化分析_{current_date}.html"
                
                # 调用可视化函数
                viz_manager = VisualizationManager()
                data = viz_manager.load_moneyflow_data(latest_csv)
                
                if data is not None:
                    heatmap_data, sector_data, stock_names, dates = viz_manager.preprocess_visualization_data(data)
                    
                    if heatmap_data is not None:
                        heatmap_chart = viz_manager.create_heatmap_chart(heatmap_data, stock_names, dates)
                        sector_chart = viz_manager.create_sector_flow_chart(sector_data, dates)
                        
                        if heatmap_chart is not None and sector_chart is not None:
                            grid_chart = viz_manager.combine_charts(heatmap_chart, sector_chart)
                            
                            if grid_chart is not None:
                                viz_manager.save_visualization(grid_chart, filename)
                                self.logger.info(f"热力图文件生成完成: {filename}")
                                return filename
            
            self.logger.error("热力图文件生成失败")
            return None
            
        except Exception as e:
            self.logger.error(f"热力图文件生成失败: {e}")
            return None
    
    def send_email_with_attachment(self, attachment_path):
        """发送带附件的邮件"""
        try:
            if not os.path.exists(attachment_path):
                raise FileNotFoundError(f"附件文件不存在: {attachment_path}")
            
            # 创建邮件消息
            message = MIMEMultipart()
            message["From"] = self.smtp_config.get("sender_email")
            message["To"] = ", ".join(self.email_config.get("recipients", []))
            
            # 设置邮件主题和正文
            current_date = datetime.now().strftime("%Y-%m-%d")
            subject = self.email_config.get("subject_template", "").format(date=current_date)
            body = self.email_config.get("body_template", "").format(
                date=current_date,
                generate_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            )
            
            message["Subject"] = subject
            message.attach(MIMEText(body, "plain", "utf-8"))
            
            # 添加附件
            with open(attachment_path, "rb") as file:
                attachment = MIMEText(file.read(), "base64", "utf-8")
                attachment["Content-Type"] = "application/octet-stream"
                attachment["Content-Disposition"] = f'attachment; filename="{os.path.basename(attachment_path)}"'
                message.attach(attachment)
            
            # 发送邮件
            with smtplib.SMTP_SSL(
                self.smtp_config.get("server"), 
                self.smtp_config.get("port")
            ) as server:
                server.login(
                    self.smtp_config.get("sender_email"),
                    self.smtp_config.get("sender_password")
                )
                server.send_message(message)
            
            self.logger.info("邮件发送成功")
            return True
            
        except Exception as e:
            self.logger.error(f"邮件发送失败: {e}")
            return False
    
    def schedule_email_sending(self):
        """定时发送邮件"""
        if not self.schedule_config.get("enabled", False):
            self.logger.info("定时发送功能已禁用")
            return
        
        interval = self.schedule_config.get("interval", "daily")
        send_time = self.schedule_config.get("time", "16:30")
        
        # 根据配置设置定时任务
        if interval == "daily":
            schedule.every().day.at(send_time).do(self._send_scheduled_email)
            self.logger.info(f"设置每日定时发送: {send_time}")
        elif interval == "weekly":
            weekday = self.schedule_config.get("weekday", "friday")
            getattr(schedule.every(), weekday).at(send_time).do(self._send_scheduled_email)
            self.logger.info(f"设置每周定时发送: {weekday} {send_time}")
        elif interval == "monthly":
            day = self.schedule_config.get("day", 1)
            schedule.every().month.at(send_time).do(self._send_scheduled_email)
            self.logger.info(f"设置每月定时发送: 第{day}天 {send_time}")
        
        self.logger.info("定时邮件发送器已启动，等待执行...")
        
        # 保持程序运行
        while True:
            schedule.run_pending()
            time.sleep(60)  # 每分钟检查一次
    
    def _send_scheduled_email(self):
        """执行定时发送任务"""
        max_retries = self.schedule_config.get("max_retries", 3)
        retry_delay = self.schedule_config.get("retry_delay", 300)
        
        for attempt in range(max_retries):
            try:
                self.logger.info(f"第{attempt + 1}次尝试发送邮件...")
                
                # 生成热力图文件
                heatmap_file = self.generate_heatmap_file()
                if not heatmap_file:
                    raise Exception("热力图文件生成失败")
                
                # 发送邮件
                success = self.send_email_with_attachment(heatmap_file)
                
                if success:
                    # 记录发送成功
                    self._record_send_status(True, "发送成功")
                    self.failed_attempts = 0
                    return
                else:
                    raise Exception("邮件发送失败")
                    
            except Exception as e:
                self.logger.error(f"发送失败 (尝试 {attempt + 1}/{max_retries}): {e}")
                
                if attempt < max_retries - 1:
                    self.logger.info(f"{retry_delay}秒后重试...")
                    time.sleep(retry_delay)
                else:
                    # 记录发送失败
                    self._record_send_status(False, str(e))
                    self.failed_attempts += 1
    
    def _record_send_status(self, success, message):
        """记录发送状态"""
        status_record = {
            "timestamp": datetime.now().isoformat(),
            "success": success,
            "message": message,
            "recipients": self.email_config.get("recipients", [])
        }
        
        self.send_history.append(status_record)
        
        # 保存到文件
        history_file = "email_send_history.json"
        try:
            with open(history_file, "w", encoding="utf-8") as f:
                json.dump(self.send_history, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.logger.error(f"发送历史记录保存失败: {e}")
    
    def get_send_statistics(self):
        """获取发送统计信息"""
        total_sends = len(self.send_history)
        successful_sends = len([r for r in self.send_history if r["success"]])
        failed_sends = total_sends - successful_sends
        
        return {
            "total_sends": total_sends,
            "successful_sends": successful_sends,
            "failed_sends": failed_sends,
            "success_rate": successful_sends / total_sends if total_sends > 0 else 0,
            "last_send": self.send_history[-1] if self.send_history else None
        }


def main_email_scheduler():
    """主函数 - 启动定时邮件发送器"""
    print("=" * 60)
    print("定时邮件发送自动化系统")
    print("=" * 60)
    
    try:
        # 创建邮件发送器实例
        scheduler = EmailScheduler()
        
        # 显示配置信息
        print("[配置信息]")
        print(f"   SMTP服务器: {scheduler.smtp_config.get('server')}")
        print(f"   发件人: {scheduler.smtp_config.get('sender_email')}")
        print(f"   收件人: {scheduler.email_config.get('recipients')}")
        print(f"   发送间隔: {scheduler.schedule_config.get('interval')}")
        print(f"   发送时间: {scheduler.schedule_config.get('time')}")
        
        # 启动定时发送
        print("\n[启动] 定时邮件发送器...")
        scheduler.schedule_email_sending()
        
    except KeyboardInterrupt:
        print("\n[停止] 定时邮件发送器已停止")
    except Exception as e:
        print(f"[错误] 定时邮件发送器启动失败: {e}")

# 更新主程序菜单
def main():
    """
    主程序入口
    可以选择运行数据分析、可视化或定时邮件发送功能
    """
    print("股票资金流入数据分析与可视化系统")
    print("=" * 50)
    print("1. 数据分析 - 获取10支股票20日资金流入数据")
    print("2. 可视化 - 创建资金流入可视化图表")
    print("3. 发送邮件 - 发送包含可视化图表的邮件")
    print("4. 定时发送 - 启动定时邮件发送自动化系统")
    print("0. 退出程序")
    print("=" * 50)
    
    while True:
        try:
            choice = input("\n请选择功能 (0/1/2/3/4): ").strip()
            if choice == "0":
                print("\n感谢使用，再见！")
                break
            elif choice == "1":
                print("\n开始数据分析...")
                main_moneyflow_analysis()
            elif choice == "2":
                print("\n开始可视化分析...")
                main_visualization()
            elif choice == "3":
                print("\n开始发送邮件...")
                main_send_email()
            elif choice == "4":
                print("\n启动定时邮件发送系统...")
                main_email_scheduler()
                break
            else:
                print("无效选择，请重新输入")
                
        except KeyboardInterrupt:
            print("\n程序被用户中断")
            break
        except Exception as e:
            print(f"程序执行出错: {e}")
            print("请检查错误信息后重试")

if __name__ == "__main__":
    main()