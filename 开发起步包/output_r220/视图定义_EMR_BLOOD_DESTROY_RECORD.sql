CREATE view  [dbo].[EMR_BLOOD_DESTROY_RECORD]
as
select b.BgId AS ID,
	b.BloodPocketNo as BLOOD_BAG_ID,--血袋编号
	case c.Id		
		when '2'	then '12'
		when '3'	then '14'
		when '4'	then '14'
		when '5'	then '12'
		when '9'	then '44'
		when '13'	then '32'
		when '14'	then '32'
		when '16'	then '5'
		when  '103' then '9'
		when  '104' then '9'
		when  '105' then '9'
		when  '106' then '9'
		when  '107' then '9'
		when  '108' then '16'
		when  '109' then '42'
			when  '114' then '33'
				when  '115' then '33'
					when  '117' then '2'
		end
			as BLOOD_KIND,--血液种类
	'' as BLOOD_SPECIFICATION,--规格
	'49557032X' as ORG_CODE,--医院组织机构代码
	'山东省第二人民医院' as ORG_NAME,--医院名称,
	b.RecoveryTime as DESTORY_DATE, --回收日期,
	'' as DESTROY_REASON,--回收原因,
	b.RecoveryUserName DESTROY_EXECUTEOR,--回收人员姓名
	'370104' as DISTRICT_CODE,--医院所属行政区划
	GetDate() as SYSTEM_TIME --数据上传时间
	from Xk_BloodBag b 
	inner join Dict_BloodBreed c on b.BloodBreedId = c.Id
	where RecoveryTime is not null
