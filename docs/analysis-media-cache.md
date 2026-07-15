# 商业数据分析图片缓存

商业分析页面会从 Excel 中提取内嵌商品图片，供结果页预览。该目录是可再生成的缓存，不属于业务数据。

## 默认策略

- 缓存位置：`$APP_DATA_DIR/analysis_media`；未设置 `APP_DATA_DIR` 时为项目根目录的 `analysis_media`。
- 保留时间：7 天（`ANALYSIS_MEDIA_TTL_SECONDS=604800`）。
- 容量上限：1 GiB（`ANALYSIS_MEDIA_MAX_BYTES=1073741824`）。
- 清理顺序：已找不到源 Excel 的缓存、已过期缓存、超过上限时最早生成的缓存。
- 正在执行的分析会保护自己的图片缓存；即使该文件单独超过容量上限，也不会在当前请求中被删除。

应用启动以及每次商业分析后都会执行清理。手工删除源 Excel 后，其缓存会在下一次启动或下一次商业分析时被识别为孤儿并回收。

## 腾讯云部署建议

将可变数据放到数据盘，而不是代码发布目录：

```bash
APP_DATA_DIR=/var/lib/amazon-bi
ANALYSIS_MEDIA_TTL_SECONDS=604800
ANALYSIS_MEDIA_MAX_BYTES=1073741824
```

三个变量必须是非负整数。设为 `0` 时，非当前分析的缓存会在下一轮清理中立即回收。环境变量缺失、非法或为负数时，服务会使用默认值。

`analysis_media/` 已加入 Git 忽略规则；这仅防止缓存被提交，不替代上述运行时清理。
